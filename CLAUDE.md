# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Daily AI + security news digest: RSS feeds → article text → Claude summaries/tags/scores → static HTML on GitHub Pages. Remote: `github.com/mvu-panw/ai_news_feed` (public). The local folder name (`ai_and_sec_news_feed`) differs from the repo name.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build.py --dry-run          # no Claude calls, no data/ writes; renders feed summaries
.venv/bin/python build.py --limit 10         # real run, capped at 10 new items (costs API tokens, updates data/)
.venv/bin/python build.py --hours 72         # widen the feed lookback window (default 36h)
python3 -m http.server -d site 8080          # preview
```

No test suite or linter. A real run needs Anthropic credentials (`ANTHROPIC_API_KEY`).

## Pipeline (`build.py` orchestrates `newsfeed/`)

1. `fetch.py`: reads `feeds.yaml`. `type: rss` (default) goes through feedparser; `type: cisa_kev` parses the CISA KEV JSON into one item per CVE (linked to NVD). Keeps the last N hours, at most 15 per feed. A failing feed is logged and skipped.
2. `dedupe.py`: item id = sha1 of the normalized URL (tracking params, `www.` and trailing slash stripped). Also drops near-duplicate titles (≥0.85 similarity) against this run and the last 3 days of stored items.
3. `extract.py`: trafilatura main-text extraction, capped at 12k chars; falls back to the feed summary when extraction fails or yields <200 chars. KEV items skip extraction.
4. `summarize.py`: `claude-opus-5-5`, effort `low`, JSON-schema structured output, batches of 20, then one "Top stories" digest call over the day's top 25. Uses the `server-side-fallback-2026-07-01` beta with `fallbacks="default"`, because security content can trip the cyber classifier. Any batch that still fails or is declined falls back to the feed summary at relevance 2 (`apply_fallback`), so a build never fails on Claude.
5. `render.py` + `templates/index.html.j2`: `site/index.html` shows the last 3 days; `site/archive/YYYY-MM-DD.html` has one page per day. Plain Jinja2, no JS framework.

All HTTP goes through `newsfeed/http.py`, which uses `truststore` (the OS trust store). Python's bundled certifi fails here behind TLS inspection, so don't replace it with plain `urllib`/`requests`/`trafilatura.fetch_url`.

## State (`data/`, committed by CI)

- `items.json`: `{"items": [...], "digests": {date: [bullets]}}`, a rolling 30 days. `added` is the build date in America/Los_Angeles and drives day grouping.
- `seen.json`: `{item_id: date}` for 90 days. Processed items and dropped duplicates go here so they're never re-summarized. Items cut by `--limit` are not recorded and are picked up next run.
- `site/` is build output and gitignored.

**Never persist full article text.** The repo and site are public; store only titles, links, and Claude's short summaries.

## Deploy

`.github/workflows/build.yml` runs daily at 14:00 UTC and on `workflow_dispatch`: build → commit `data/` → deploy `site/` to Pages. Requires the `ANTHROPIC_API_KEY` repo secret and Pages source set to "GitHub Actions".

When adding a feed to `feeds.yaml`, test it through `newsfeed.http.get` first. CISA's advisories RSS and schneier.com return 403 to scripted clients, and Anthropic has no RSS feed.
