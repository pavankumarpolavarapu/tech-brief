"""Brief-updates MCP server for Hacker News.

- Headlines and individual stories: official HN API (Firebase).
- Keyword search: Algolia HN Search API.
"""

import asyncio
import functools
import html
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, Literal, ParamSpec, TypeVar

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tech_brief.gather.github import get_github_releases as _get_github_releases
from tech_brief.gather.github import get_trending_repos as _get_trending_repos
from tech_brief.gather.models_hf import get_model_releases as _get_model_releases
from tech_brief.gather.models_hf import get_trending_models as _get_trending_models
from tech_brief.gather.news import get_tech_news as _get_tech_news
from tech_brief.gather.news import list_categories as _list_categories
from tech_brief.gather.papers import get_papers as _get_papers
from tech_brief.gather.watchlist import fetch_page as _fetch_page
from tech_brief.gather.watchlist import list_watchlist as _list_watchlist
from tech_brief.http import default_fetcher
from tech_brief.readable import fetch_readable

HN_API = "https://hacker-news.firebaseio.com/v0"
ALGOLIA_API = "https://hn.algolia.com/api/v1"
HN_ITEM = "https://news.ycombinator.com/item?id="

mcp = MCPServer("tech-brief")

_P = ParamSpec("_P")
_R = TypeVar("_R")


def _user_errors(fn: Callable[_P, Awaitable[_R]]) -> Callable[_P, Awaitable[_R]]:
    """Report bad arguments as deliberate tool errors.

    The framework hides the text of a plain ValueError ("unexpected exception"), so a client
    would never see the valid category names our validation builds. ToolError passes through.
    """

    @functools.wraps(fn)
    async def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        try:
            return await fn(*args, **kwargs)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def _text(raw: str | None) -> str:
    """Convert HN's HTML snippets to plain text."""
    if not raw:
        return ""
    raw = re.sub(r"<p>", "\n\n", raw)
    return html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()


def _iso(ts: int | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def _story(id: str | int, title: str, url: str | None, **extra: Any) -> dict[str, Any]:
    hn_url = f"{HN_ITEM}{id}"
    return {
        "id": str(id),
        "title": title,
        "url": url or hn_url,  # Ask/Tell HN posts have no external link
        "hn_url": hn_url,
        "link": f"[{title}]({url or hn_url})",
        **extra,
    }


async def _item(client: httpx.AsyncClient, id: int | str) -> dict[str, Any] | None:
    resp = await client.get(f"{HN_API}/item/{id}.json")
    resp.raise_for_status()
    item: dict[str, Any] | None = resp.json()  # None for unknown ids
    return item


@mcp.tool()
@_user_errors
async def get_headlines(limit: int = 20) -> list[dict[str, Any]]:
    """Get the current Hacker News front page, in rank order. `limit` is capped at 50."""
    limit = max(1, min(limit, 50))
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(f"{HN_API}/topstories.json")
        resp.raise_for_status()
        items = await asyncio.gather(*(_item(client, i) for i in resp.json()[:limit]))
    return [
        _story(
            it["id"],
            it.get("title", ""),
            it.get("url"),
            points=it.get("score"),
            author=it.get("by"),
            comments=it.get("descendants"),
            created_at=_iso(it.get("time")),
        )
        for it in items
        if it and not it.get("dead") and not it.get("deleted")
    ]


@mcp.tool()
@_user_errors
async def get_article(
    id: str,
    max_comments: int = 10,
    include_content: bool = True,
    max_content_chars: int = 8000,
) -> dict[str, Any]:
    """Get one Hacker News story by id: the linked article's text plus top-level comments.

    Use ids from `get_headlines` or `search_stories`. For link posts the external page
    is fetched and its readable text returned in `content` (cut to `max_content_chars`;
    `content_error` explains failures). Set `include_content` false to skip that.
    `max_comments` limits top-level comments (max 50).
    """
    max_comments = max(0, min(max_comments, 50))
    max_content_chars = max(500, min(max_content_chars, 50000))
    async with httpx.AsyncClient(timeout=15) as client:
        it = await _item(client, id)
        if not it:
            raise ValueError(f"No Hacker News item with id {id}")
        kids = it.get("kids", [])
        # Fetch a few extra since some comments are dead/deleted and get skipped.
        comments_task = asyncio.gather(*(_item(client, k) for k in kids[: max_comments * 2]))
        if include_content and it.get("url"):
            content, comments = await asyncio.gather(
                fetch_readable(default_fetcher(), it["url"], max_content_chars), comments_task
            )
        else:
            content, comments = {}, await comments_task
    top = [
        {"author": c.get("by"), "text": _text(c.get("text"))}
        for c in comments
        if c and c.get("text") and not c.get("dead") and not c.get("deleted")
    ][:max_comments]
    return _story(
        it["id"],
        it.get("title", ""),
        it.get("url"),
        author=it.get("by"),
        points=it.get("score"),
        created_at=_iso(it.get("time")),
        text=_text(it.get("text")),
        total_comments=it.get("descendants"),
        **content,
        top_comments=top,
    )


@mcp.tool()
@_user_errors
async def search_stories(
    query: str, limit: int = 20, sort_by_date: bool = False
) -> list[dict[str, Any]]:
    """Search Hacker News stories by keyword (Algolia).

    Results are ranked by relevance, or newest first if `sort_by_date` is true.
    `limit` is capped at 50.
    """
    limit = max(1, min(limit, 50))
    endpoint = "search_by_date" if sort_by_date else "search"
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            f"{ALGOLIA_API}/{endpoint}",
            params={"query": query, "tags": "story", "hitsPerPage": limit},
        )
        resp.raise_for_status()
    return [
        _story(
            h["objectID"],
            h.get("title") or "",
            h.get("url"),
            points=h.get("points"),
            author=h.get("author"),
            comments=h.get("num_comments"),
            created_at=h.get("created_at"),
        )
        for h in resp.json()["hits"]
    ]


@mcp.tool()
def list_categories() -> dict[str, dict[str, int]]:
    """List feed categories and subcategories with feed counts (no network calls).

    Call this first, then pass a `category` or `subcategory` to the news tools so only the
    relevant feeds are fetched.
    """
    return _list_categories()


@mcp.tool()
@_user_errors
async def get_tech_news(
    category: str | None = None,
    subcategory: str | None = None,
    hours: int = 240,
    limit: int = 40,
) -> dict[str, Any]:
    """Recent posts from vetted STEM/tech feeds in one category or subcategory.

    A category or subcategory is required (see `list_categories`); only those feeds are
    fetched. Pass `category="all"` when the user wants every category: it fetches all feeds
    with no per-call feed cap (slower; raise `limit` to see more of the merged result).
    Returns `items` (newest first), `errors` naming any feed that failed, and
    `truncated` with `skipped_subcategories` when a category was too large for one call.
    `hours` drops older items (undated items are kept, marked `date_precision: unknown`).
    """
    return dict(
        await _get_tech_news(
            default_fetcher(),
            category=category,
            subcategory=subcategory,
            hours=hours,
            limit=limit,
        )
    )


@mcp.tool()
@_user_errors
async def get_github_releases(repos: list[str] | None = None, hours: int = 240) -> dict[str, Any]:
    """Latest stable release of each GitHub repo (first-party signal, `official: true`).

    Defaults to the AI tooling repos the briefing follows (Codex, Claude Code, Gemini CLI,
    Transformers); pass `repos` as `owner/repo` strings for others. Drafts and prereleases
    are excluded. Set `GITHUB_TOKEN` in the server environment to avoid API rate limits.
    """
    return dict(await _get_github_releases(default_fetcher(), repos=repos, hours=hours))


@mcp.tool()
@_user_errors
async def get_trending_repos(
    since: Literal["daily", "weekly", "monthly"] = "daily", language: str | None = None
) -> dict[str, Any]:
    """GitHub trending repositories. A popularity signal, not a release or an endorsement."""
    return dict(await _get_trending_repos(default_fetcher(), since=since, language=language))


@mcp.tool()
@_user_errors
async def get_papers(
    groups: list[str] | None = None, query: str | None = None, limit: int = 10
) -> dict[str, Any]:
    """Newest arXiv papers. `groups` picks from ai (default), math, physics, stats.

    `limit` applies per group. `query` is a raw arXiv search_query (for example
    `cat:cs.CR`) and overrides `groups`.
    """
    return dict(await _get_papers(default_fetcher(), groups=groups, query=query, limit=limit))


@mcp.tool()
@_user_errors
async def get_model_releases(hours: int = 336) -> dict[str, Any]:
    """First-party model releases: lab feeds, new Hugging Face org model cards, vendor pages.

    Every item is `official: true`. `release_kind`/`model_id` appear only where the source
    states them. Popularity lists (trending) are a separate tool and never mixed in.
    """
    return dict(await _get_model_releases(default_fetcher(), hours=hours))


@mcp.tool()
@_user_errors
async def get_trending_models(limit: int = 10) -> dict[str, Any]:
    """Hugging Face trending models. A popularity signal, not an official release."""
    return dict(await _get_trending_models(default_fetcher(), limit=limit))


@mcp.tool()
def list_watchlist(kind: str | None = None) -> list[dict[str, str]]:
    """Official pages with no stable feed (model release pages, product changelogs, newsrooms).

    `kind` is model_pages, product_pages or industry. Read one with `fetch_page`.
    """
    try:
        return _list_watchlist(kind)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
@_user_errors
async def fetch_page(url: str, max_chars: int = 8000) -> dict[str, Any]:
    """Readable text of a page from `list_watchlist`. Other hosts are refused.

    `content_error` explains failures (blocked, not HTML, needs JavaScript).
    """
    return await _fetch_page(default_fetcher(), url=url, max_chars=max_chars)


def main() -> None:
    # stdio transport (default). Never print to stdout here: it carries the protocol.
    mcp.run()


if __name__ == "__main__":
    main()
