"""Pull main article text with trafilatura. Text is kept in memory only, never written to data/."""
import logging
from concurrent.futures import ThreadPoolExecutor

import trafilatura

from . import http

log = logging.getLogger(__name__)

MAX_CHARS = 12000  # enough for a summary; keeps each Claude batch a predictable size


def _extract_one(item: dict) -> str:
    if item["source"] == "CISA KEV":  # structured already; NVD pages are JS-heavy
        return item["feed_summary"]
    try:
        html = http.get(item["url"])
        text = trafilatura.extract(html, include_comments=False, include_tables=False, favor_precision=True)
    except Exception as exc:
        log.info("extract failed for %s: %s", item["url"], exc)
        text = None
    if not text or len(text) < 200:  # paywall, JS-only page, or a stub
        return item["feed_summary"]
    if len(text) > MAX_CHARS:
        log.info("article text cut to %d chars: %s", MAX_CHARS, item["url"])
        text = text[:MAX_CHARS]
    return text


def add_text(items: list[dict], workers: int = 8) -> dict[str, str]:
    """Return {item_id: article_text}."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        texts = list(pool.map(_extract_one, items))
    return {item["id"]: text for item, text in zip(items, texts)}
