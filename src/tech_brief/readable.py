"""Readable text from web pages, shared by get_article and fetch_page."""

import asyncio
import re
from collections.abc import Collection
from typing import Any
from urllib.parse import urlsplit

import lxml.html
import trafilatura

from tech_brief.http import Fetched, Fetcher, FetchError

# Pages can be large (the Claude Code changelog is ~5 MB) but only the first 50k characters
# are ever returned, so page reads accept more than the 2 MB feed cap.
READABLE_MAX_BYTES = 8_000_000
MAX_REDIRECTS = 5


def _xpath(node: Any, query: str) -> list[Any]:
    """lxml's xpath() has a very broad return type; these queries always return elements."""
    result: list[Any] = node.xpath(query)
    return result


def extract_text(page: str) -> str | None:
    """Readable text from HTML: trafilatura first, plain <article>/<main> text as fallback."""
    text: str | None = trafilatura.extract(page, include_comments=False, include_tables=True)
    if text:
        return text
    try:
        doc = lxml.html.fromstring(page)
    except Exception:
        return None
    for bad in _xpath(doc, "//script|//style|//nav|//header|//footer|//aside|//form|//noscript"):
        bad.drop_tree()
    root = next((r[0] for q in ("//article", "//main", "//body") if (r := _xpath(doc, q))), None)
    if root is None:
        return None
    blocks = _xpath(root, ".//p|.//h1|.//h2|.//h3|.//h4|.//li|.//pre|.//blockquote")
    parts = (re.sub(r"\s+", " ", el.text_content()).strip() for el in blocks)
    return "\n\n".join(p for p in parts if p) or None


async def _fetch_checked(fetcher: Fetcher, url: str, allowed_hosts: Collection[str]) -> Fetched:
    """Follow redirects by hand, refusing any hop whose host is not allowed (before requesting)."""
    for _ in range(MAX_REDIRECTS + 1):
        fetched = await fetcher.fetch(url, max_bytes=READABLE_MAX_BYTES, follow_redirects=False)
        if fetched.redirect_to is None:
            return fetched
        target = urlsplit(fetched.redirect_to)
        if target.scheme not in ("http", "https") or target.hostname not in allowed_hosts:
            where = target.hostname or fetched.redirect_to
            raise FetchError(f"redirect to {where} refused: not on the watchlist")
        url = fetched.redirect_to
    raise FetchError("too many redirects")


async def fetch_readable(
    fetcher: Fetcher,
    url: str,
    max_chars: int,
    *,
    allowed_hosts: Collection[str] | None = None,
    include_final_url: bool = False,
) -> dict[str, Any]:
    """Download a page and extract its readable text. Never raises.

    With `allowed_hosts`, every redirect hop is checked against it before being requested.
    """
    if not url.startswith(("http://", "https://")):
        return {"content_error": "unsupported URL scheme"}
    try:
        if allowed_hosts is None:
            fetched = await fetcher.fetch(url, max_bytes=READABLE_MAX_BYTES)
        else:
            fetched = await _fetch_checked(fetcher, url, allowed_hosts)
        ctype = fetched.content_type
        if "html" not in ctype and "xml" not in ctype:
            return {"content_error": f"not an HTML page ({ctype or 'unknown type'})"}
        text = await asyncio.to_thread(extract_text, fetched.text())
    except FetchError as e:
        return {"content_error": str(e)}
    except Exception as e:  # parse errors etc.: report, don't fail the tool
        return {"content_error": f"{type(e).__name__}: {e}"}
    if not text:
        return {"content_error": "could not extract readable text (page may need JavaScript)"}
    truncated = len(text) > max_chars
    result: dict[str, Any] = {"content": text[:max_chars], "content_truncated": truncated}
    if include_final_url:
        result["final_url"] = fetched.final_url
    return result
