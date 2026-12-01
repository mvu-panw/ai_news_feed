"""URL normalization, stable item ids, and near-duplicate title detection."""
import hashlib
import re
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|source$)")
TITLE_SIMILARITY = 0.85


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower().removeprefix("www."), path, urlencode(query), ""))


def item_id(url: str) -> str:
    return hashlib.sha1(normalize_url(url).encode()).hexdigest()[:12]


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", title.lower())


def filter_new(items: list[dict], seen: set[str], known_titles: list[str]) -> tuple[list[dict], list[str]]:
    """Split unseen items into (fresh, duplicate_ids).

    Duplicates are near-identical titles (same story from another outlet or a feed repost); the caller
    should record their ids as seen so they are not re-checked. `seen` is not modified."""
    titles = [_norm_title(t) for t in known_titles]
    ids = set(seen)
    fresh, duplicates = [], []
    for item in items:
        if item["id"] in ids:
            continue
        ids.add(item["id"])
        t = _norm_title(item["title"])
        if any(SequenceMatcher(None, t, other).ratio() >= TITLE_SIMILARITY for other in titles):
            duplicates.append(item["id"])
            continue
        titles.append(t)
        fresh.append(item)
    return fresh, duplicates
