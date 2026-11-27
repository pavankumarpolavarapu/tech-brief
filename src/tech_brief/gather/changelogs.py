"""Vendor model changelog pages (Mistral, QwenCloud), parsed from their server-rendered HTML.

Both parsers target the markup checked on 2026-11-26 and return an empty list, never an
exception, when a page's structure is not recognised.
"""

import asyncio
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import lxml.html

from tech_brief import sources
from tech_brief.http import Fetcher, FetchError
from tech_brief.models import Item, SourceError, make_item, make_result, within_hours

ITEMS_PER_SOURCE = 5
_LONG_DATE = re.compile(r"[A-Z][a-z]+ \d{1,2}, \d{4}")
_SECTION_ID = re.compile(r"^[a-z]+-\d{1,2}-\d{4}$")
_MODEL_ID = re.compile(r"^[\w./-]+$")


def _xpath(node: Any, query: str) -> list[Any]:
    """lxml's xpath() has a very broad return type; these queries always return elements."""
    result: list[Any] = node.xpath(query)
    return result


def _iso_date(text: str) -> str | None:
    try:
        return datetime.strptime(text.strip(), "%B %d, %Y").date().isoformat()
    except ValueError:
        return None


def _text(node: Any) -> str:
    return " ".join(str(node.text_content()).split())


def parse_mistral_changelog(html: str, *, source_url: str) -> list[Item]:
    """Release notes tagged "Models" but not "Deprecation".

    Each note is an <a href=".../release-note/..."> card with <time>, tag <span>s and an <h3>.
    """
    doc = lxml.html.fromstring(html)
    items: list[Item] = []
    for card in _xpath(doc, "//a[contains(@href, '/resources/release-note/')]"):
        times = _xpath(card, ".//time")
        titles = _xpath(card, ".//h3")
        if not times or not titles:
            continue
        tags = {_text(span) for span in _xpath(card, "./div/span")}
        if "Models" not in tags or "Deprecation" in tags:
            continue  # deprecation notices are also tagged Models but are not releases
        items.append(
            make_item(
                title=_text(titles[0]),
                url=urljoin(source_url, card.get("href")),
                source="Mistral AI Changelog",
                published=_iso_date(_text(times[0])),
                official=True,
                extra={"release_kind": "changelog"},
            )
        )
    return items


def parse_qwen_changelog(
    html: str, *, source_url: str, include_prefixes: Sequence[str]
) -> list[Item]:
    """Dated <div id="month-day-year"> sections, each with <h3> model titles and summaries."""
    doc = lxml.html.fromstring(html)
    prefixes = tuple(p.lower() for p in include_prefixes)
    items: list[Item] = []
    for section in _xpath(doc, "//div[@id]"):
        section_id = section.get("id") or ""
        if not _SECTION_ID.match(section_id):
            continue
        found = _LONG_DATE.search(_text(section))
        published = _iso_date(found.group(0)) if found else None
        for heading in _xpath(section, ".//h3"):
            title = _text(heading)
            lowered = title.lower()
            if not title or lowered.endswith(" retired"):
                continue  # retirement notices are not releases
            if prefixes and not lowered.startswith(prefixes):
                continue
            following = heading.getnext()
            summary = _text(following) if following is not None and following.tag == "span" else ""
            extra: dict[str, Any] = {"release_kind": "changelog"}
            if _MODEL_ID.match(title):
                extra["model_id"] = title
            items.append(
                make_item(
                    title=title,
                    url=f"{source_url}#{section_id}",
                    source="QwenCloud Changelog",
                    published=published,
                    official=True,
                    raw_summary=summary,
                    extra=extra,
                )
            )
    return items


async def _one(
    fetcher: Fetcher, changelog: sources.Changelog, hours: int, now: datetime
) -> tuple[list[Item], SourceError | None]:
    source = f"{changelog.name} Changelog"
    try:
        html = await fetcher.get_text(changelog.url)
        if changelog.parser == "mistral":
            items = parse_mistral_changelog(html, source_url=changelog.url)
        else:
            items = parse_qwen_changelog(
                html, source_url=changelog.url, include_prefixes=changelog.include_prefixes
            )
    except FetchError as exc:
        return [], SourceError(source=source, error=str(exc))
    except Exception as exc:  # an unparseable page must never fail the tool
        return [], SourceError(source=source, error=f"{type(exc).__name__}: {exc}")
    if not items:  # every card is parsed before the hours filter, so none means a redesign
        return [], SourceError(source=source, error="markup not recognised: no entries found")
    recent = [i for i in make_result(items, [])["items"] if within_hours(i, hours, now)]
    return recent[:ITEMS_PER_SOURCE], None


async def fetch_changelog_releases(
    fetcher: Fetcher, hours: int, now: datetime | None = None
) -> tuple[list[Item], list[SourceError]]:
    moment = now or datetime.now(timezone.utc)
    outcomes = await asyncio.gather(
        *(_one(fetcher, c, hours, moment) for c in sources.MODEL_CHANGELOGS)
    )
    items: list[Item] = []
    errors: list[SourceError] = []
    for source_items, error in outcomes:
        items.extend(source_items)
        if error:
            errors.append(error)
    return items, errors
