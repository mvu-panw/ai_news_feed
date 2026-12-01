---
description: Collect new AI & security stories, summarize them, and publish the site
---

Update the news feed. Running this command is the user's go-ahead to commit and push `data/` to `main` at the end.

1. `git pull --ff-only`, then `.venv/bin/python build.py collect` (add `--limit N` or `--hours H` only if the user asked). If the venv is missing: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
2. If it reports 0 new stories, say so and stop.
3. Read `data/pending.json`. For **every** item, write an entry to `data/summaries.json`:
   ```json
   {"items": [{"id": "...", "summary": "...", "why_it_matters": "...", "tags": ["..."], "relevance": 3}],
    "digest": ["...", "..."]}
   ```
   - `summary`: 2–3 plain, factual sentences built only from the item's `title`, `text` and `feed_summary`. Name the vendors, products, CVEs, threat actors or models involved. No hype, nothing the source doesn't say.
   - `why_it_matters`: one sentence on the practical impact for defenders or teams deploying AI. Use `""` for filler items.
   - `tags`: 2–5 short lowercase tags (`ransomware`, `cve`, `llm`, `agents`, `supply-chain`, `nvidia`, …). Reuse tags already in `data/items.json` where they fit.
   - `relevance` 1–5: 5 = major incident, actively exploited vuln, or significant model/platform launch; 1 = minor, promotional, or off-topic. Most items are 2–3.
   - `digest`: 3–5 one-sentence bullets on the most important developments in this batch. Group related items; plain text.
   - **Drop** instead of summarizing: (a) the same story from other outlets. Keep the most detailed or primary-source item, and add the others' outlets in its summary only if useful. (b) Sponsored posts, webinars/videos, and non-news. Write `{"id": "...", "drop": true, "reason": "duplicate of <id>" | "sponsored"}`. When a news item already covers a CISA KEV entry, drop the KEV item.
   - CISA KEV items are terse by design. Summarize the vuln and the remediation due date, and score actively exploited bugs in widely deployed products at 4+.
   - Write in your own words. Don't copy sentences from `text` (the repo is public).
4. `.venv/bin/python build.py apply`. It must report 0 fallbacks; if any item fell back, you missed its id.
5. `.venv/bin/python build.py render`. Spot-check `site/index.html` (story count, digest present).
6. `git add data/ && git commit -m "news: <date> (<N> stories)"`, then `git push`. The Pages workflow deploys on push.
7. Report: story count by category, the digest bullets, and the site URL https://mvu-panw.github.io/ai_news_feed/.
