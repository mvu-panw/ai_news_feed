"""Pull main article text with trafilatura. Text is kept in memory only, never written to data/."""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import trafilatura
from youtube_transcript_api import IpBlocked, RequestBlocked, YouTubeTranscriptApi

from . import http

log = logging.getLogger(__name__)

MAX_CHARS = 1500  # enough for Claude Code to summarize; keeps a whole update within one session


VIDEO_SKIP_SECONDS = 60  # intros and sponsor reads
VIDEO_WINDOW = 1500
VIDEO_PAUSE_SECONDS = 2  # transcripts are fetched one at a time; YouTube blocks bursts


class _Blocked(Exception):
    pass


def _transcript_excerpt(item: dict) -> str:
    """~3k chars of captions: a window after the intro plus one from the middle. Never persisted."""
    try:
        snippets = YouTubeTranscriptApi().fetch(item["video_id"], languages=["en", "en-US", "en-GB"]).snippets
    except (IpBlocked, RequestBlocked) as exc:
        raise _Blocked from exc
    except Exception as exc:  # disabled captions, livestreams, library/format changes
        log.info("no transcript for %s: %s", item["url"], type(exc).__name__)
        return item["feed_summary"]
    body = [s for s in snippets if s.start >= VIDEO_SKIP_SECONDS] or snippets
    text = " ".join(s.text.replace("\n", " ") for s in body)
    if len(text) <= 2 * VIDEO_WINDOW:
        return f"[transcript] {text}"
    mid = len(text) // 2
    return f"[transcript, excerpts] {text[:VIDEO_WINDOW]} […] {text[mid:mid + VIDEO_WINDOW]} […]"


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
        text = text[:MAX_CHARS] + " […]"
    return text


def _add_transcripts(videos: list[dict]) -> dict[str, str]:
    """Sequential, paced; once YouTube blocks this IP, the rest fall back to descriptions."""
    out, blocked = {}, False
    for n, item in enumerate(videos):
        if blocked:
            out[item["id"]] = item["feed_summary"]
            continue
        try:
            out[item["id"]] = _transcript_excerpt(item)
        except _Blocked:
            log.warning("YouTube is blocking transcript requests from this IP; "
                        "%d videos fall back to descriptions this run", len(videos) - n)
            blocked = True
            out[item["id"]] = item["feed_summary"]
        time.sleep(VIDEO_PAUSE_SECONDS)
    return out


def add_text(items: list[dict], workers: int = 8) -> dict[str, str]:
    """Return {item_id: excerpt}: article text in parallel, video transcripts one at a time."""
    videos = [i for i in items if i.get("kind") == "video"]
    articles = [i for i in items if i.get("kind") != "video"]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        texts = dict(zip((i["id"] for i in articles), pool.map(_extract_one, articles)))
    texts.update(_add_transcripts(videos))
    return texts
