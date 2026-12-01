"""Summarize, tag and score items with Claude (structured JSON output)."""
import json
import logging

import anthropic

log = logging.getLogger(__name__)

MODEL = "claude-opus-5-5"
BATCH_SIZE = 20
# Security news (CVEs, exploits) can trip the cyber safety classifier. With server-side
# fallbacks the API re-runs a declined request on a fallback model instead of failing.
BETAS = ["server-side-fallback-2026-07-01"]

SYSTEM_PROMPT = """You edit a daily AI and cybersecurity news digest read by a technical sales engineer \
at a security vendor. Readers want to know what happened and why it matters to enterprise AI and security teams.

For each article you are given, write:
- summary: 2-3 plain, factual sentences. Name the vendors, products, CVEs, threat actors or models involved. \
No hype, no speculation beyond the article.
- why_it_matters: one sentence on the practical impact for defenders or teams deploying AI.
- tags: 2-5 short lowercase tags (e.g. "ransomware", "llm", "cve", "supply-chain", "agents", "nvidia").
- relevance: 1-5. 5 = major incident, actively exploited vuln, or significant model/platform launch; \
1 = minor, promotional, or off-topic.

Return one entry per article, using the article's id exactly as given. Only use what the article says."""

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "summary": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "relevance": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
                },
                "required": ["id", "summary", "why_it_matters", "tags", "relevance"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

DIGEST_SCHEMA = {
    "type": "object",
    "properties": {"bullets": {"type": "array", "items": {"type": "string"}}},
    "required": ["bullets"],
    "additionalProperties": False,
}


def _call(client: anthropic.Anthropic, user_content: str, schema: dict, system: str) -> dict | None:
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=BETAS,
        fallbacks="default",
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": user_content}],
    )
    u = response.usage
    log.info(
        "claude %s: in=%s cache_read=%s cache_write=%s out=%s stop=%s",
        response.model, u.input_tokens, u.cache_read_input_tokens,
        u.cache_creation_input_tokens, u.output_tokens, response.stop_reason,
    )
    if response.stop_reason == "refusal":
        details = response.stop_details
        log.warning("request declined (category=%s)", details.category if details else None)
        return None
    if response.stop_reason == "max_tokens":
        log.warning("response hit max_tokens; skipping this batch")
        return None
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def _format_batch(batch: list[dict], texts: dict[str, str]) -> str:
    parts = []
    for item in batch:
        parts.append(
            f'<article id="{item["id"]}">\n<title>{item["title"]}</title>\n'
            f'<source>{item["source"]} ({item["category"]})</source>\n'
            f'<text>\n{texts[item["id"]]}\n</text>\n</article>'
        )
    return "Summarize these articles:\n\n" + "\n\n".join(parts)


def summarize(items: list[dict], texts: dict[str, str]) -> None:
    """Add summary/why_it_matters/tags/relevance to each item in place.

    Items in a batch that fails or is declined keep their feed summary and get relevance 2."""
    client = anthropic.Anthropic()
    for start in range(0, len(items), BATCH_SIZE):
        batch = items[start : start + BATCH_SIZE]
        try:
            result = _call(client, _format_batch(batch, texts), ITEM_SCHEMA, SYSTEM_PROMPT)
        except (anthropic.APIError, json.JSONDecodeError) as exc:
            log.warning("batch %d failed: %s", start // BATCH_SIZE, exc)
            result = None
        by_id = {r["id"]: r for r in (result or {}).get("items", [])}
        for item in batch:
            r = by_id.get(item["id"])
            if r:
                item.update(summary=r["summary"], why_it_matters=r["why_it_matters"],
                            tags=[t.lower() for t in r["tags"]][:5], relevance=r["relevance"])
            else:
                apply_fallback(item)


def apply_fallback(item: dict) -> None:
    item.update(summary=item["feed_summary"], why_it_matters="", tags=[], relevance=2)


DIGEST_PROMPT = """You write the "Top stories" section of a daily AI and cybersecurity digest. \
Given today's summarized items, write 3-5 bullets covering the most important developments. \
Each bullet is one sentence; group related items into one bullet. Plain text, no markdown."""


def digest(items: list[dict]) -> list[str]:
    top = sorted(items, key=lambda i: i.get("relevance", 0), reverse=True)[:25]
    if not top:
        return []
    lines = [f'- [{i["category"]}] {i["title"]} (relevance {i["relevance"]}): {i["summary"]}' for i in top]
    try:
        result = _call(anthropic.Anthropic(), "Today's items:\n" + "\n".join(lines), DIGEST_SCHEMA, DIGEST_PROMPT)
    except (anthropic.APIError, json.JSONDecodeError) as exc:
        log.warning("digest failed: %s", exc)
        return []
    return (result or {}).get("bullets", [])
