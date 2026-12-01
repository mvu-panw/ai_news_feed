"""Render data/items.json into static HTML under site/."""
import shutil
from collections import defaultdict
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

INDEX_DAYS = 3


def _env(template_dir: Path) -> Environment:
    return Environment(loader=FileSystemLoader(template_dir), autoescape=select_autoescape(["html", "j2"]))


MAX_DIGEST_LINKS = 6


def _link(source: str, title: str, url: str) -> dict:
    return {"source": source, "title": title, "url": url}


def _digest(bullets: list, by_id: dict[str, dict]) -> list[dict]:
    """Each bullet links its stories' own articles first, then other outlets' coverage, up to MAX_DIGEST_LINKS."""
    out = []
    for b in bullets:
        if isinstance(b, str):  # older entries without source ids
            out.append({"text": b, "sources": []})
            continue
        items = [by_id[i] for i in b.get("ids", []) if i in by_id]
        candidates = [_link(i["source"], i["title"], i["url"]) for i in items]
        candidates += [_link(a["source"], a["title"], a["url"]) for i in items for a in i.get("also", [])]
        sources, seen_urls = [], set()
        for link in candidates:
            if link["url"] not in seen_urls and len(sources) < MAX_DIGEST_LINKS:
                seen_urls.add(link["url"])
                sources.append(link)
        out.append({"text": b["text"], "sources": sources})
    return out


def _days(items: list[dict], digests: dict[str, list]) -> list[dict]:
    by_id = {i["id"]: i for i in items}
    by_day: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        by_day[item["added"]].append(item)
    days = []
    for date in sorted(by_day, reverse=True):
        day_items = sorted(by_day[date], key=lambda i: (i.get("relevance", 0), i["published"]), reverse=True)
        days.append({
            "date": date,
            "digest": _digest(digests.get(date, []), by_id),
            "sections": [
                {"key": cat, "label": label, "stories": [i for i in day_items if i["category"] == cat]}
                for cat, label in (("security", "Security"), ("ai", "AI"))
            ],
            "count": len(day_items),
        })
    return days


def render(items: list[dict], digests: dict[str, list[str]], built_at: str, template_dir: Path, out_dir: Path) -> None:
    env = _env(template_dir)
    page = env.get_template("index.html.j2")
    days = _days(items, digests)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "archive").mkdir(parents=True)

    (out_dir / "index.html").write_text(
        page.render(days=days[:INDEX_DAYS], all_days=days, built_at=built_at, root=".", title="AI & Security News"))
    for day in days:
        (out_dir / "archive" / f"{day['date']}.html").write_text(
            page.render(days=[day], all_days=days, built_at=built_at, root="..", title=f"AI & Security News – {day['date']}"))
