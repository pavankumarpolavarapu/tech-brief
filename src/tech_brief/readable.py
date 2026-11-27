"""Readable text from web pages, shared by get_article and fetch_page."""

import asyncio
import re
from typing import Any

import lxml.html
import trafilatura

from tech_brief.http import Fetcher, FetchError

# Pages can be large (the Claude Code changelog is ~5 MB) but only the first 50k characters
# are ever returned, so page reads accept more than the 2 MB feed cap.
READABLE_MAX_BYTES = 8_000_000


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


async def fetch_readable(fetcher: Fetcher, url: str, max_chars: int) -> dict[str, Any]:
    """Download a page and extract its readable text. Never raises."""
    if not url.startswith(("http://", "https://")):
        return {"content_error": "unsupported URL scheme"}
    try:
        fetched = await fetcher.fetch(url, max_bytes=READABLE_MAX_BYTES)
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
    return {"content": text[:max_chars], "content_truncated": truncated}
