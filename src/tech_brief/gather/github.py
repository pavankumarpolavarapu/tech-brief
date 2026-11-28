"""GitHub releases (API) and trending repositories (HTML)."""

import asyncio
import os
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import quote

import lxml.html

from tech_brief.http import Fetcher, FetchError
from tech_brief.models import (
    Item,
    Result,
    SourceError,
    make_item,
    make_result,
    require_hours,
    within_hours,
)
from tech_brief.sources import GITHUB_RELEASE_REPOS

_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_TODAY = re.compile(r"([\d,]+)\s+stars\s+(?:today|this week|this month)")
Since = Literal["daily", "weekly", "monthly"]


def _plain_markdown(text: str) -> str:
    text = re.sub(r"(?m)^\s{0,3}(?:#{1,6}|[-*+>])\s*", "", text)
    return text.replace("**", "").replace("`", "")


async def _releases_for(
    fetcher: Fetcher, repo: str, hours: int, now: datetime, headers: dict[str, str]
) -> tuple[list[Item], SourceError | None]:
    """Latest stable release only.

    `/releases/latest` is used instead of the list endpoint: it excludes drafts and
    prereleases server-side, and a list page for busy repos (openai/codex: ~330 KB per
    release, newest entries all alpha prereleases) exceeds the fetcher's body cap.
    """
    source = f"GitHub Release · {repo}"
    try:
        release = await fetcher.get_json(
            f"https://api.github.com/repos/{repo}/releases/latest", headers=headers
        )
    except FetchError as exc:
        message = str(exc)
        if message.startswith("404"):
            message = "404: no stable release (or repo not found)"
        elif message.startswith(("403", "429")) and "Authorization" not in headers:
            message += " (GitHub rate limit? set GITHUB_TOKEN)"
        return [], SourceError(source=source, error=message)
    if not isinstance(release, dict):
        return [], SourceError(source=source, error="unexpected response shape")
    if release.get("draft") or release.get("prerelease"):
        return [], None

    try:
        tag = str(release.get("tag_name") or "")
        item = make_item(
            title=f"{repo} {release.get('name') or tag}",
            url=str(release.get("html_url") or ""),
            source=source,
            published=release.get("published_at"),
            official=True,
            raw_summary=_plain_markdown(str(release.get("body") or "")),
            extra={"repo": repo, "tag": tag},
        )
    except Exception as exc:  # odd field types upstream must not fail the whole tool
        return [], SourceError(source=source, error=f"{type(exc).__name__}: {exc}")
    if item["url"] and within_hours(item, hours, now):
        return [item], None
    return [], None


async def get_github_releases(
    fetcher: Fetcher,
    *,
    repos: Sequence[str] | None = None,
    hours: int = 240,
    now: datetime | None = None,
) -> Result:
    require_hours(hours)
    chosen = list(repos) if repos is not None else list(GITHUB_RELEASE_REPOS)
    for repo in chosen:
        if not _REPO.match(repo):
            raise ValueError(f"invalid repo {repo!r}: expected owner/repo")
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    moment = now or datetime.now(timezone.utc)

    outcomes = await asyncio.gather(
        *(_releases_for(fetcher, r, hours, moment, headers) for r in chosen)
    )
    items: list[Item] = []
    errors: list[SourceError] = []
    for repo_items, error in outcomes:
        items.extend(repo_items)
        if error:
            errors.append(error)
    return make_result(items, errors)


def _xpath(node: Any, query: str) -> list[Any]:
    """lxml's xpath() has a very broad return type; these queries always return elements."""
    result: list[Any] = node.xpath(query)
    return result


def _number(text: str) -> int | None:
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def _parse_trending(html: str) -> list[Item]:
    doc = lxml.html.fromstring(html)
    rows: list[Any] = _xpath(
        doc, "//article[contains(concat(' ', normalize-space(@class), ' '), ' Box-row ')]"
    )
    items: list[Item] = []
    for row in rows:
        links: list[Any] = _xpath(row, ".//h2//a[@href]")
        if not links:
            continue
        path = links[0].get("href").strip("/")
        desc: list[Any] = _xpath(row, ".//p")
        lang: list[Any] = _xpath(row, ".//*[@itemprop='programmingLanguage']")
        stars: list[Any] = _xpath(
            row, ".//a[substring(@href, string-length(@href) - 10) = '/stargazers']"
        )
        today = _TODAY.search(row.text_content())
        items.append(
            make_item(
                title=path,
                url=f"https://github.com/{path}",
                source="GitHub Trending",
                raw_summary=desc[0].text_content() if desc else "",
                extra={
                    "signal": "popularity",
                    "stars_today": _number(today.group(1)) if today else None,
                    "stars": _number(stars[0].text_content()) if stars else None,
                    "language": lang[0].text_content().strip() if lang else None,
                },
            )
        )
    return items


async def get_trending_repos(
    fetcher: Fetcher, *, since: Since = "daily", language: str | None = None
) -> Result:
    if since not in ("daily", "weekly", "monthly"):
        raise ValueError(f"since must be daily, weekly or monthly, got {since!r}")
    url = "https://github.com/trending"
    if language:
        url += "/" + quote(language.strip().lower(), safe="")
    source = "GitHub Trending"
    try:
        html = await fetcher.get_text(url, params={"since": since})
        items = _parse_trending(html)
    except FetchError as exc:
        return make_result([], [SourceError(source=source, error=str(exc))])
    except Exception as exc:  # markup changes must not fail the tool
        return make_result([], [SourceError(source=source, error=f"{type(exc).__name__}: {exc}")])
    if not items:
        return make_result(
            [], [SourceError(source=source, error="markup not recognised: no repository rows")]
        )
    return make_result(items, [])
