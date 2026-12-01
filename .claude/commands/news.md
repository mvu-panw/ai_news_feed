---
description: Collect new AI & security stories, summarize them, and publish the site
---

Update the news feed. Running this command is the user's go-ahead to commit and push `data/` to `main` at the end.

1. `git pull --ff-only`, then `.venv/bin/python build.py collect` (add `--limit N` or `--hours H` only if the user asked). If the venv is missing: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
2. If it reports 0 new stories, say so and stop.
3. Read `data/pending.json`. Write **one entry per item** to `data/summaries.json`:
   ```json
   {"items": [
      {"id": "...", "summary": "...", "why_it_matters": "...", "tags": ["..."], "relevance": 3},
      {"id": "...", "summary": "...", "why_it_matters": "...", "tags": ["..."], "relevance": 2, "category": "security"},
      {"id": "...", "duplicate_of": "<kept id>"},
      {"id": "...", "drop": true, "reason": "sponsored"}],
    "digest": [{"text": "...", "ids": ["<item id>", "..."]}]}
   ```
   - `summary`: 2–3 plain, factual sentences built only from the item's `title`, `text` and `feed_summary`. Name the vendors, products, CVEs, threat actors or models involved. No hype, nothing the source doesn't say.
   - `why_it_matters`: one sentence on the practical impact for defenders or teams deploying AI. Use `""` for filler items.
   - `tags`: 2–5 short lowercase tags (`ransomware`, `cve`, `llm`, `agents`, `supply-chain`, `nvidia`, …). Reuse tags already in `data/items.json` where they fit.
   - `relevance` 1–5: 5 = major incident, actively exploited vuln, or significant model/platform launch; 1 = minor, promotional, or off-topic. Most items are 2–3.
   - `category` (optional): set it when the feed's default is wrong. General-tech feeds (WSJ Tech, The Information, Protos, TechCrunch) mix topics.
   - **Same story from several outlets** (outlets use different headlines, so look past the title): keep the most detailed or primary-source item and mark the others `{"id", "duplicate_of": "<kept id>"}`. They appear as "Also covered by" links on the kept story and as extra source links in the digest. The kept id may also be a story already in `data/items.json` from an earlier update. When a news item covers a CISA KEV entry, the KEV item is the duplicate.
   - **Drop** (`"drop": true` with a short `reason`): sponsored posts, webinars/videos with no news, quote posts, and stories that are neither AI nor security (common from WSJ, The Information, Protos).
   - `digest`: 3–5 one-sentence bullets on the most important developments. Group related items, and list every kept story a bullet draws on in `ids`; those become the bullet's source links.
   - CISA KEV items are terse by design. Summarize the vuln and the remediation due date, and score actively exploited bugs in widely deployed products at 4+. Palo Alto Networks advisories: name the product, CVE and severity.
   - **Videos** (`"kind": "video"`; `text` starts with `[transcript…]`, or is just the description if no captions):
     - Summarize what's actually said, and attribute opinions and predictions to the speaker ("On All-In, Chamath argued…", "Matthew Berman thinks…"). Transcript excerpts are partial, so don't claim the video "concludes" anything you didn't see.
     - Commentary and reaction channels (Wes Roth, Matthew Berman, AI Explained, Two Minute Papers) get relevance ≤3 unless they report new facts. If a video only covers a story already in this batch or in `items.json`, mark it `duplicate_of` that story.
     - All-In and other general podcasts: summarize only the AI or security segment, with `category` set accordingly; drop the episode as off-topic if it has none.
     - Conference talks (DEF CON, Black Hat, SANS): summarize the research finding or technique.
     - Drop promos, livestream/training ads, trailers and event recaps with no news. Description-only videos with nothing substantive should be dropped, not guessed at.
   - Paywalled sources (WSJ, The Information) often have only a headline and a one-line teaser. Summarize what's there and don't guess.
   - Write in your own words. Don't copy sentences from `text` (the repo is public).
4. `.venv/bin/python build.py apply`. It must report 0 fallbacks and no warnings; a fallback means you missed an id, and an unknown-id warning means a typo in `duplicate_of` or `ids`.
5. `.venv/bin/python build.py render`. Spot-check `site/index.html` (story count, and digest bullets with `Sources:` links).
6. `git add data/ && git commit -m "news: <date> (<N> stories)"`, then `git push`. The Pages workflow deploys on push.
7. Report: story count by category, the digest bullets, and the site URL https://mvu-panw.github.io/ai_news_feed/.
