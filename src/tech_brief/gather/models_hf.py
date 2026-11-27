"""Hugging Face model signals."""

import asyncio
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote, urlsplit

from lxml import etree

from tech_brief import sources
from tech_brief.feeds import parse_feed
from tech_brief.gather.changelogs import fetch_changelog_releases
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

HF_MODELS_API = "https://huggingface.co/api/models"
TRENDING_SOURCE = "Hugging Face Trending"


async def get_trending_models(fetcher: Fetcher, *, limit: int = 10) -> Result:
    """Models by Hugging Face's trending score. A popularity signal, never `official`."""
    if limit <= 0:
        raise ValueError(f"limit must be a positive integer, got {limit}")
    try:
        payload: Any = await fetcher.get_json(
            HF_MODELS_API, params={"sort": "trendingScore", "direction": -1, "limit": limit}
        )
    except FetchError as exc:
        return make_result([], [SourceError(source=TRENDING_SOURCE, error=str(exc))])
    if not isinstance(payload, list):
        return make_result(
            [], [SourceError(source=TRENDING_SOURCE, error="unexpected response shape")]
        )

    items: list[Item] = []
    for model in payload:
        if not isinstance(model, dict) or not model.get("id"):
            continue
        model_id = str(model["id"])
        items.append(
            make_item(
                title=model_id,
                url=f"https://huggingface.co/{model_id}",
                source=TRENDING_SOURCE,
                published=model.get("createdAt"),
                official=False,
                extra={
                    "signal": "popularity",
                    "likes": model.get("likes"),
                    "pipeline_tag": model.get("pipeline_tag"),
                    "trending_score": model.get("trendingScore"),
                },
            )
        )
    return make_result(items, [])


FEED_ITEMS_PER_FEED = 5
MODELS_PER_ORG = 2
SITEMAP_ITEMS = 5


def _recent(items: list[Item], hours: int, now: datetime, cap: int) -> list[Item]:
    newest_first = make_result(items, [])["items"]
    return [i for i in newest_first if within_hours(i, hours, now)][:cap]


async def _from_feed(
    fetcher: Fetcher, feed: sources.Feed, hours: int, now: datetime
) -> tuple[list[Item], SourceError | None]:
    try:
        items = parse_feed(await fetcher.get_bytes(feed.url), source=feed.name, official=True)
    except FetchError as exc:
        return [], SourceError(source=feed.name, error=str(exc))
    except Exception as exc:  # a bad feed must never fail the tool
        return [], SourceError(source=feed.name, error=f"{type(exc).__name__}: {exc}")
    return _recent(items, hours, now, FEED_ITEMS_PER_FEED), None


async def _from_org(
    fetcher: Fetcher, name: str, author: str, hours: int, now: datetime
) -> tuple[list[Item], SourceError | None]:
    source = f"{name} · Hugging Face"
    try:
        payload: Any = await fetcher.get_json(
            HF_MODELS_API,
            params={"author": author, "sort": "createdAt", "direction": -1, "limit": 6},
        )
    except FetchError as exc:
        return [], SourceError(source=source, error=str(exc))
    if not isinstance(payload, list):
        return [], SourceError(source=source, error="unexpected response shape")
    try:
        items = [
            make_item(
                title=model["id"],
                url=f"https://huggingface.co/{model['id']}",
                source=source,
                published=model.get("createdAt"),
                official=True,
                extra={"release_kind": "open-weights", "model_id": model["id"], "org": name},
            )
            for model in payload
            if isinstance(model, dict) and isinstance(model.get("id"), str) and model["id"]
        ]
    except Exception as exc:  # odd field types upstream must not fail the whole tool
        return [], SourceError(source=source, error=f"{type(exc).__name__}: {exc}")
    return _recent(items, hours, now, MODELS_PER_ORG), None


def _local(tag: Any) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


async def _from_sitemap(
    fetcher: Fetcher, sitemap: sources.Sitemap, hours: int, now: datetime
) -> tuple[list[Item], SourceError | None]:
    source = f"{sitemap.name} Sitemap"
    try:
        body = await fetcher.get_bytes(sitemap.url)
        parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
        root = etree.fromstring(body, parser)
        if root is None or _local(root.tag) != "urlset":
            raise ValueError("not a sitemap")
    except FetchError as exc:
        return [], SourceError(source=source, error=str(exc))
    except Exception as exc:
        return [], SourceError(source=source, error=f"{type(exc).__name__}: {exc}")

    items: list[Item] = []
    for entry in root.iter():
        if _local(entry.tag) != "url":
            continue
        fields = {_local(c.tag): (c.text or "").strip() for c in entry}
        loc = fields.get("loc", "")
        if not loc or not any(part in loc for part in sitemap.include):
            continue
        title = unquote(urlsplit(loc).path.rstrip("/").split("/")[-1]).replace("-", " ").strip()
        if not title:
            continue
        items.append(
            make_item(
                title=title,
                url=loc,
                source=sitemap.name,
                published=fields.get("lastmod") or None,
                official=True,
                extra={"title_from_slug": True},
            )
        )
    if not items:  # nothing under the include paths at all: the site layout changed
        return [], SourceError(
            source=source, error=f"no URLs under {list(sitemap.include)} in the sitemap"
        )
    return _recent(items, hours, now, SITEMAP_ITEMS), None


async def get_model_releases(
    fetcher: Fetcher, *, hours: int = 336, now: datetime | None = None
) -> Result:
    """First-party model releases: lab feeds, Hugging Face org model cards, vendor pages.

    `release_kind` and `model_id` are only set where the source states them (HF org model
    cards, changelog parsers); nothing is inferred from titles.
    """
    require_hours(hours)
    moment = now or datetime.now(timezone.utc)

    jobs = [
        *(_from_feed(fetcher, f, hours, moment) for f in sources.feeds_for("ai-ml", "labs")),
        *(_from_org(fetcher, name, author, hours, moment) for name, author in sources.MODEL_ORGS),
        *(_from_sitemap(fetcher, s, hours, moment) for s in sources.SITEMAPS),
    ]
    outcomes = await asyncio.gather(*jobs)
    changelog_items, changelog_errors = await fetch_changelog_releases(fetcher, hours, now=moment)

    items: list[Item] = list(changelog_items)
    errors: list[SourceError] = list(changelog_errors)
    for source_items, error in outcomes:
        items.extend(source_items)
        if error:
            errors.append(error)
    return make_result(items, errors)
