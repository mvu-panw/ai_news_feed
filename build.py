"""News feed build, in three steps. No LLM API calls: Claude Code writes the summaries between collect and apply.

  python build.py collect [--hours H] [--limit N]
      Fetch feeds, drop seen/duplicate stories, extract article excerpts → data/pending.json (gitignored).
  python build.py apply
      Merge data/summaries.json (written by Claude Code) with data/pending.json into data/items.json,
      record ids in data/seen.json, then delete both working files.
  python build.py render [--preview]
      Render data/items.json → site/. --preview also shows pending stories with their feed summaries.

data/summaries.json format (one entry per pending item):
  {"items": [{"id", "summary", "why_it_matters", "tags": [...], "relevance": 1-5, "category"?: "ai"|"security"}
             | {"id", "duplicate_of": "<kept id>"}          # same story: becomes an extra source link
             | {"id", "drop": true, "reason": "sponsored"}, ...],   # not published at all
   "digest": [{"text": "Top story bullet", "ids": ["<item id>", ...]}, ...]}
"""
import argparse
import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from newsfeed import dedupe, extract, fetch, render

ROOT = Path(__file__).parent
DATA = ROOT / "data"
ITEMS_FILE = DATA / "items.json"
SEEN_FILE = DATA / "seen.json"
PENDING_FILE = DATA / "pending.json"
SUMMARIES_FILE = DATA / "summaries.json"
KEEP_ITEMS_DAYS = 30
KEEP_SEEN_DAYS = 90
TZ = ZoneInfo("America/Los_Angeles")

log = logging.getLogger("build")


def _load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, obj) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def _default_hours(store: dict) -> int:
    """Look back to the last update (plus a 12h margin), between 36h and 7 days."""
    if not store["items"]:
        return 36
    last = datetime.fromisoformat(max(i["added"] for i in store["items"])).replace(tzinfo=TZ)
    gap = (datetime.now(TZ) - last).total_seconds() / 3600
    return int(min(max(gap + 12, 36), 168))


def collect(hours: int | None, limit: int | None) -> None:
    today = datetime.now(TZ).date()
    store = _load(ITEMS_FILE, {"items": [], "digests": {}})
    seen = _load(SEEN_FILE, {})
    hours = hours or _default_hours(store)
    log.info("reading feeds from the last %dh", hours)

    candidates = fetch.fetch_all(fetch.load_feeds(ROOT / "feeds.yaml"), hours=hours, seen=set(seen))
    recent_titles = [i["title"] for i in store["items"] if i["added"] >= (today - timedelta(days=3)).isoformat()]
    new, duplicate_ids = dedupe.filter_new(candidates, set(seen), recent_titles)
    if limit:
        new = new[:limit]
    texts = extract.add_text(new) if new else {}
    for item in new:
        item["text"] = texts[item["id"]]

    _save(PENDING_FILE, {"collected": today.isoformat(), "items": new, "duplicate_ids": duplicate_ids})
    log.info("%d candidates, %d new (%d security, %d ai), %d near-duplicates → %s",
             len(candidates), len(new), sum(i["category"] == "security" for i in new),
             sum(i["category"] == "ai" for i in new), len(duplicate_ids), PENDING_FILE.relative_to(ROOT))


def apply() -> None:
    if not PENDING_FILE.exists():
        sys.exit("No data/pending.json: run `python build.py collect` first.")
    pending = _load(PENDING_FILE, None)
    summaries = _load(SUMMARIES_FILE, {"items": [], "digest": []})
    by_id = {s["id"]: s for s in summaries.get("items", [])}
    date = pending["collected"]

    store = _load(ITEMS_FILE, {"items": [], "digests": {}})
    seen = _load(SEEN_FILE, {})
    missing, dropped, duplicates = [], 0, []
    for item in pending["items"]:
        item.pop("text", None)  # never persist article text: the repo is public
        s = by_id.get(item["id"])
        seen[item["id"]] = date
        if s and s.get("duplicate_of"):  # same story elsewhere: keep only as an extra source link
            duplicates.append((s["duplicate_of"], item))
            continue
        if s and s.get("drop"):  # sponsored / non-news / off-topic: record as seen, don't publish
            dropped += 1
            continue
        if s:
            item.pop("feed_summary", None)  # publisher's text; only kept when it's the fallback summary
            item.update(summary=s["summary"], why_it_matters=s.get("why_it_matters", ""),
                        tags=[t.lower() for t in s.get("tags", [])][:5], relevance=int(s.get("relevance", 2)))
            if s.get("category") in ("ai", "security"):
                item["category"] = s["category"]
        else:
            missing.append(item["title"])
            item.update(summary=item["feed_summary"], why_it_matters="", tags=[], relevance=2)
        item["added"] = date
        store["items"].append(item)

    published = {i["id"]: i for i in store["items"]}
    for target, dup in duplicates:
        if target not in published:
            log.warning("duplicate_of unknown id %s (%s); dropping", target, dup["title"])
            continue
        also = published[target].setdefault("also", [])
        if all(a["url"] != dup["url"] for a in also):
            also.append({"source": dup["source"], "title": dup["title"], "url": dup["url"]})
    for item_id in pending["duplicate_ids"]:
        seen[item_id] = date

    digest = []
    for bullet in summaries.get("digest", []):
        ids = [i for i in bullet.get("ids", []) if i in published]
        if len(ids) != len(bullet.get("ids", [])):
            log.warning("digest bullet references unknown ids: %s", set(bullet.get("ids", [])) - set(ids))
        digest.append({"text": bullet["text"], "ids": ids})
    if digest:  # a second update on the same date adds its bullets in front of the earlier ones
        earlier = [b for b in store["digests"].get(date, []) if b not in digest]
        store["digests"][date] = digest + earlier

    item_cutoff = (datetime.fromisoformat(date) - timedelta(days=KEEP_ITEMS_DAYS)).date().isoformat()
    seen_cutoff = (datetime.fromisoformat(date) - timedelta(days=KEEP_SEEN_DAYS)).date().isoformat()
    store["items"] = [i for i in store["items"] if i["added"] >= item_cutoff]
    store["digests"] = {d: b for d, b in store["digests"].items() if d >= item_cutoff}
    seen = {k: v for k, v in seen.items() if v >= seen_cutoff}

    _save(ITEMS_FILE, store)
    _save(SEEN_FILE, seen)
    PENDING_FILE.unlink()
    SUMMARIES_FILE.unlink(missing_ok=True)
    n_pub = len(pending["items"]) - dropped - len(duplicates)
    log.info("applied %s: %d published (%d summarized, %d fell back to feed summary), "
             "%d merged as extra sources, %d dropped",
             date, n_pub, n_pub - len(missing), len(missing), len(duplicates), dropped)
    for title in missing:
        log.warning("no summary for: %s", title)


def render_site(preview: bool) -> None:
    store = _load(ITEMS_FILE, {"items": [], "digests": {}})
    items = list(store["items"])
    if preview and PENDING_FILE.exists():
        pending = _load(PENDING_FILE, None)
        for item in pending["items"]:
            items.append({k: v for k, v in item.items() if k != "text"} | {
                "summary": item["feed_summary"], "why_it_matters": "", "tags": [], "relevance": 2,
                "added": pending["collected"]})
    built_at = datetime.now(TZ).strftime("%Y-%m-%d %H:%M %Z")
    render.render(items, store["digests"], built_at, ROOT / "templates", ROOT / "site")
    log.info("rendered %d items to site/", len(items))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--hours", type=int, help="feed lookback; default = since last update, 36h–7d")
    c.add_argument("--limit", type=int, help="max new stories")
    sub.add_parser("apply")
    r = sub.add_parser("render")
    r.add_argument("--preview", action="store_true", help="include unsummarized pending stories")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if args.cmd == "collect":
        collect(args.hours, args.limit)
    elif args.cmd == "apply":
        apply()
    else:
        render_site(args.preview)


if __name__ == "__main__":
    main()
