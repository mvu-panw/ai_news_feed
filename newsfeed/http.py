"""Shared HTTP GET using the OS trust store (works behind TLS-inspecting proxies and in CI)."""
import ssl
import urllib.request

import truststore

USER_AGENT = "Mozilla/5.0 (compatible; ai-news-feed/1.0; +https://github.com/mvu-panw/ai_news_feed)"
_CTX = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
# Also make third-party libraries (requests-based youtube-transcript-api) use the OS trust store.
truststore.inject_into_ssl()


def get(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, context=_CTX, timeout=timeout) as resp:
        return resp.read()
