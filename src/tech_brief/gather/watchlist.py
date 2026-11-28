"""Watchlist pages (no stable feed): listing and readable-text fetch."""

from typing import Any
from urllib.parse import urlsplit

from tech_brief import sources
from tech_brief.http import Fetcher
from tech_brief.readable import fetch_readable

KINDS = ("model_pages", "product_pages", "industry")


def list_watchlist(kind: str | None = None) -> list[dict[str, str]]:
    """Official pages without a stable feed. No network calls."""
    if kind is not None and kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; valid: {list(KINDS)}")
    return [
        {
            "name": e.name,
            "url": e.url,
            "kind": e.kind,
            "country": e.country,
            "category": e.category,
        }
        for e in sources.WATCHLIST
        if kind is None or e.kind == kind
    ]


async def fetch_page(fetcher: Fetcher, *, url: str, max_chars: int = 8000) -> dict[str, Any]:
    """Readable text of a watchlist page. Only hosts on the watchlist are fetched."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ValueError("only http or https URLs are supported")
    allowed = {urlsplit(e.url).hostname for e in sources.WATCHLIST}
    if parts.hostname not in allowed:
        raise ValueError(f"url host is not on the watchlist (see list_watchlist): {parts.hostname}")
    max_chars = max(500, min(max_chars, 50000))
    hosts = {h for h in allowed if h} | sources.REDIRECT_HOSTS
    content = await fetch_readable(
        fetcher, url, max_chars, allowed_hosts=hosts, include_final_url=True
    )
    return {"url": url, **content}
