"""Daily build: fetch feeds → extract text → dedupe → summarize with Claude → render site/.

Usage:
  python build.py                # full run; needs Anthropic credentials; updates data/
  python build.py --dry-run      # no Claude calls, no data/ writes; renders feed summaries to site/
  python build.py --limit 10     # summarize at most 10 new items (cheap test run)
"""
import argparse
import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from newsfeed import dedupe, extract, fetch, render, summarize

ROOT = Path(__file__).parent
DATA = ROOT / "data"
ITEMS_FILE = DATA / "items.json"
SEEN_FILE = DATA / "seen.json"
KEEP_ITEMS_DAYS = 30
KEEP_SEEN_DAYS = 90
TZ = ZoneInfo("America/Los_Angeles")

log = logging.getLogger("build")


def _load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, obj) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="skip Claude and don't write data/")
    ap.add_argument("--limit", type=int, help="max new items to process")
    ap.add_argument("--hours", type=int, default=36, help="how far back to read feeds")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    today = datetime.now(TZ).date()
    store = _load(ITEMS_FILE, {"items": [], "digests": {}})
    seen: dict[str, str] = _load(SEEN_FILE, {})

    # Prune old history.
    item_cutoff = (today - timedelta(days=KEEP_ITEMS_DAYS)).isoformat()
    seen_cutoff = (today - timedelta(days=KEEP_SEEN_DAYS)).isoformat()
    store["items"] = [i for i in store["items"] if i["added"] >= item_cutoff]
    store["digests"] = {d: b for d, b in store["digests"].items() if d >= item_cutoff}
    seen = {k: v for k, v in seen.items() if v >= seen_cutoff}

    feeds = fetch.load_feeds(ROOT / "feeds.yaml")
    candidates = fetch.fetch_all(feeds, hours=args.hours)
    recent_titles = [i["title"] for i in store["items"] if i["added"] >= (today - timedelta(days=3)).isoformat()]
    new, duplicate_ids = dedupe.filter_new(candidates, set(seen), recent_titles)
    if args.limit:
        new = new[: args.limit]
    log.info("%d candidates, %d new, %d near-duplicates dropped", len(candidates), len(new), len(duplicate_ids))

    for item in new:
        item["added"] = today.isoformat()

    if args.dry_run:
        for item in new:
            summarize.apply_fallback(item)
        items, digests = store["items"] + new, dict(store["digests"])
    else:
        if new:
            texts = extract.add_text(new)
            summarize.summarize(new, texts)
        store["items"].extend(new)
        todays = [i for i in store["items"] if i["added"] == today.isoformat()]
        if new and todays:
            bullets = summarize.digest(todays)
            if bullets:
                store["digests"][today.isoformat()] = bullets
        for item_id in [i["id"] for i in new] + duplicate_ids:
            seen[item_id] = today.isoformat()
        _save(ITEMS_FILE, store)
        _save(SEEN_FILE, seen)
        items, digests = store["items"], store["digests"]

    built_at = datetime.now(TZ).strftime("%Y-%m-%d %H:%M %Z")
    render.render(items, digests, built_at, ROOT / "templates", ROOT / "site")
    log.info("rendered %d items to site/", len(items))


if __name__ == "__main__":
    main()
