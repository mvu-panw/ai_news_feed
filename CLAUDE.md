# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

AI + security news digest: RSS feeds → article excerpts → **summaries written by Claude Code in-session** → static HTML on GitHub Pages. No LLM API calls and no API key anywhere; the user chose this to keep it free. Updates happen only when the user asks (`/news`, defined in `.claude/commands/news.md`, which is the full update procedure). Remote: `github.com/mvu-panw/ai_news_feed` (public); the local folder name differs. Site: https://mvu-panw.github.io/ai_news_feed/

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build.py collect [--limit N] [--hours H]   # → data/pending.json
.venv/bin/python build.py apply                             # data/summaries.json + pending → data/items.json, seen.json
.venv/bin/python build.py render [--preview]                # → site/ (--preview shows pending stories unsummarized)
python3 -m http.server -d site 8080
.venv/bin/python -c "from newsfeed.http import get; print(get('URL')[:300])"   # check a feed before adding it
```

No test suite or linter.

## How the pieces fit

- `collect`: `newsfeed/fetch.py` reads `feeds.yaml`. `type: rss` goes through feedparser; `type: cisa_kev` turns the CISA KEV JSON into one item per CVE, linked to NVD; `type: newsroom` handles sites with no RSS (Anthropic, CoreWeave, Nebius): it takes the first 12 `link_pattern` matches on the listing page, skips seen ids, and reads each article's date from its page metadata. `type: youtube` (`channel_id`) reads the channel's RSS feed, skips Shorts (the feed links them as `/shorts/`), and keeps the newest 3 videos per channel per collect. The user's original source list is `Industry News Feed - Sheet1.csv`; `feeds.yaml` is the live config, and its header lists the sources that can't be used and why. Then `dedupe.py` (id = sha1 of the normalized URL, plus near-duplicate titles ≥0.85 against this batch and the last 3 days), then `extract.py`: trafilatura with a 1,500-char excerpt and feed-summary fallback. Videos instead get two ~1,500-char caption windows, one after the first 60s and one from the middle, via `youtube-transcript-api`, fetched one at a time with a 2s pause. After an `IpBlocked`/`RequestBlocked` response the rest of the run uses descriptions (YouTube blocked this network on 2026-12-01 after parallel fetches). That library is unofficial and can break or be rate-limited; livestreams and premieres raise `VideoUnplayable`; any failure falls back to the description. Transcripts, like article text, are never committed. The default lookback is "since the last update + 12h", clamped to 36h–7d, so skipped days aren't lost.
- Claude Code reads `data/pending.json` and writes `data/summaries.json`; the format is in `build.py`'s docstring and the rules are in `.claude/commands/news.md`. Each entry is a summary, a `duplicate_of` link, or a `drop`. Digest bullets are `{"text", "ids"}`. Both files are gitignored working files.
- `apply`: merges them, **strips `text`** (and `feed_summary` once an item has its own summary), attaches `duplicate_of` items to the kept story as `also: [{source, title, url}]`, applies `category` overrides, stamps `added` with the collect date (America/Los_Angeles), records item and duplicate ids in `seen.json` (90 days), and prunes `items.json` to 30 days. Items without a summary fall back to the feed summary at relevance 2, and their titles are logged.
- `render`: `newsfeed/render.py` + `templates/index.html.j2`. Digest bullets link their stories' URLs first, then `also` URLs, up to 6. `index.html` shows the last 3 update dates; `archive/<date>.html` has one page per date.
- All HTTP goes through `newsfeed/http.py` (`truststore`, the OS trust store; it also calls `truststore.inject_into_ssl()` so `requests`-based libraries work). The local network does TLS inspection, so bundled certifi fails. Don't switch to plain `urllib`/`requests`/`trafilatura.fetch_url`.

**Never commit article text or copied sentences.** The repo and site are public; only titles, links and original short summaries go in `data/`.

## Deploy

`.github/workflows/build.yml` runs on every push to `main`: it runs `build.py render` and deploys `site/` to Pages. It has no schedule and no secrets. `site/` is gitignored. To redeploy without a new commit (e.g. after a transient Pages failure), run `gh workflow run build.yml`; it has a `workflow_dispatch` trigger.

Before adding a feed to `feeds.yaml`, test it through `newsfeed.http.get`. CISA's advisories RSS and schneier.com return 403 to scripted clients; Anthropic has no RSS feed.
