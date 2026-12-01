"""Read feeds.yaml and return recent entries as plain dicts."""
import calendar
import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from urllib.parse import urljoin

import feedparser
import trafilatura
import yaml

from . import http
from .dedupe import item_id

log = logging.getLogger(__name__)

PER_FEED_CAP = 15


def load_feeds(path: str) -> list[dict]:
    with open(path) as f:
        feeds = yaml.safe_load(f)["feeds"]
    for feed in feeds:
        if feed["category"] not in ("ai", "security"):
            raise ValueError(f"{feed['name']}: category must be 'ai' or 'security'")
    return feeds


def _strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
    return None


def _make_item(feed: dict, title: str, url: str, published: datetime, summary: str) -> dict:
    return {
        "id": item_id(url),
        "title": title.strip(),
        "url": url,
        "source": feed["name"],
        "category": feed["category"],
        "published": published.isoformat(timespec="seconds"),
        "feed_summary": summary[:600],
    }


def _fetch_rss(feed: dict, since: datetime) -> list[dict]:
    parsed = feedparser.parse(http.get(feed["url"]))
    items = []
    for entry in parsed.entries:
        published = _entry_time(entry)
        url = entry.get("link")
        if not url or not published or published < since:
            continue
        summary = _strip_html(entry.get("summary", ""))
        items.append(_make_item(feed, entry.get("title", url), url, published, summary))
    items.sort(key=lambda i: i["published"], reverse=True)
    return items[:PER_FEED_CAP]


def _fetch_cisa_kev(feed: dict, since: datetime) -> list[dict]:
    data = json.loads(http.get(feed["url"]))
    items = []
    for v in data.get("vulnerabilities", []):
        added = datetime.strptime(v["dateAdded"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        # KEV only has a date; count anything added on or after the window's start day.
        if added < since.replace(hour=0, minute=0, second=0, microsecond=0):
            continue
        cve = v["cveID"]
        title = f"{cve}: {v.get('vendorProject', '')} {v.get('product', '')} – {v.get('vulnerabilityName', '')}"
        summary = v.get("shortDescription", "")
        if v.get("knownRansomwareCampaignUse") == "Known":
            summary += " Known to be used in ransomware campaigns."
        summary += f" CISA remediation due date: {v.get('dueDate', 'n/a')}."
        url = f"https://nvd.nist.gov/vuln/detail/{cve}"
        items.append(_make_item(feed, title, url, added, summary))
    return items


YOUTUBE_PER_CHANNEL = 3  # channels like DEF CON / NVIDIA bulk-upload


def _fetch_youtube(feed: dict, since: datetime) -> list[dict]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={feed['channel_id']}"
    parsed = feedparser.parse(http.get(url))
    items = []
    for entry in parsed.entries:
        published = _entry_time(entry)
        link = entry.get("link", "")
        if not published or published < since or "/shorts/" in link:  # the feed links Shorts as /shorts/<id>
            continue
        item = _make_item(feed, entry.get("title", link), link, published, _strip_html(entry.get("summary", "")))
        item.update(kind="video", video_id=entry.get("yt_videoid"))
        items.append(item)
    items.sort(key=lambda i: i["published"], reverse=True)
    return items[:YOUTUBE_PER_CHANNEL]


NEWSROOM_MAX_LINKS = 12


def _fetch_newsroom(feed: dict, since: datetime, seen: set[str]) -> list[dict]:
    """Sites without RSS: take article links from the listing page, read each article's date from its metadata.

    feeds.yaml keys: link_pattern (regex; group 1 = href), exclude (hrefs to skip, e.g. category pages)."""
    page = http.get(feed["url"]).decode("utf-8", "ignore")
    exclude = set(feed.get("exclude", []))
    hrefs = [h for h in dict.fromkeys(re.findall(feed["link_pattern"], page)) if h not in exclude]
    items = []
    for href in hrefs[:NEWSROOM_MAX_LINKS]:
        url = urljoin(feed["url"], href)
        if item_id(url) in seen:
            continue
        try:
            meta = trafilatura.extract_metadata(http.get(url))
        except Exception as exc:
            log.info("newsroom page failed %s: %s", url, exc)
            continue
        if not meta or not meta.date:
            continue
        published = datetime.strptime(meta.date[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if published < since.replace(hour=0, minute=0, second=0, microsecond=0):
            continue
        items.append(_make_item(feed, meta.title or url, url, published, meta.description or ""))
    return items


FETCHERS = {"rss": _fetch_rss, "cisa_kev": _fetch_cisa_kev, "newsroom": _fetch_newsroom, "youtube": _fetch_youtube}


def fetch_all(feeds: list[dict], hours: int = 36, seen: set[str] | None = None) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    items: list[dict] = []
    for feed in feeds:
        kind = feed.get("type", "rss")
        try:
            got = _fetch_newsroom(feed, since, seen or set()) if kind == "newsroom" else FETCHERS[kind](feed, since)
            log.info("%-28s %3d recent items", feed["name"], len(got))
            items.extend(got)
        except Exception as exc:  # one broken feed shouldn't stop the build
            log.warning("%-28s FAILED: %s", feed["name"], exc)
    return items
