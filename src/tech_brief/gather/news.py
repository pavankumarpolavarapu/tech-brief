"""Category-routed news gathering: only the requested feeds are fetched."""

import asyncio
from collections import Counter
from datetime import datetime, timezone

from tech_brief import sources
from tech_brief.feeds import parse_feed
from tech_brief.http import Fetcher, FetchError
from tech_brief.models import (
    Item,
    Result,
    SourceError,
    make_result,
    require_hours,
    within_hours,
)
from tech_brief.sources import Feed

MAX_FEEDS_PER_CALL = 15
ALL_CATEGORIES = "all"  # explicit opt-in: every feed, no per-call cap


class NewsResult(Result):
    truncated: bool
    skipped_subcategories: list[str]


def list_categories() -> dict[str, dict[str, int]]:
    """The taxonomy with feed counts per subcategory. No network calls."""
    counts = Counter((f.category, f.subcategory) for f in sources.FEEDS)
    return {
        category: {sub: counts[(category, sub)] for sub in subs}
        for category, subs in sources.TAXONOMY.items()
    }


def _validate(
    category: str | None, subcategory: str | None, hours: int, limit: int, per_feed: int
) -> None:
    require_hours(hours)
    for name, value in (("limit", limit), ("per_feed", per_feed)):
        if value <= 0:
            raise ValueError(f"{name} must be a positive integer, got {value}")
    categories = list(sources.TAXONOMY)
    subcategories = [s for subs in sources.TAXONOMY.values() for s in subs]
    if category is None and subcategory is None:
        raise ValueError(
            f"pass a category or subcategory, or category={ALL_CATEGORIES!r} for every feed. "
            f"categories: {categories}; subcategories: {subcategories}"
        )
    if category == ALL_CATEGORIES:
        if subcategory is not None:
            raise ValueError(f"category={ALL_CATEGORIES!r} cannot be combined with a subcategory")
        return
    if category is not None and category not in sources.TAXONOMY:
        raise ValueError(f"unknown category {category!r}; valid: {categories}")
    if subcategory is not None and subcategory not in subcategories:
        raise ValueError(f"unknown subcategory {subcategory!r}; valid: {subcategories}")
    if (
        category is not None
        and subcategory is not None
        and subcategory not in sources.TAXONOMY[category]
    ):
        raise ValueError(
            f"subcategory {subcategory!r} is not in category {category!r}; "
            f"its subcategories: {list(sources.TAXONOMY[category])}"
        )


def _select(feeds: list[Feed]) -> tuple[list[Feed], list[str]]:
    """Take whole subcategories in order while the total stays within the per-call cap."""
    groups: dict[str, list[Feed]] = {}
    for feed in feeds:
        groups.setdefault(feed.subcategory, []).append(feed)
    selected: list[Feed] = []
    skipped: list[str] = []
    room = True
    for sub, members in groups.items():
        if room and len(selected) + len(members) <= MAX_FEEDS_PER_CALL:
            selected.extend(members)
        elif room and not selected:  # a single subcategory larger than the cap
            selected = members[:MAX_FEEDS_PER_CALL]
            skipped.append(sub)
            room = False
        else:
            room = False
            skipped.append(sub)
    return selected, skipped


async def _gather_one(fetcher: Fetcher, feed: Feed) -> tuple[list[Item], SourceError | None]:
    try:
        body = await fetcher.get_bytes(feed.url)
        items = parse_feed(
            body,
            source=feed.name,
            official=feed.official,
            extra={
                "category": feed.category,
                "subcategory": feed.subcategory,
                "authority": feed.authority,
                "discovery_only": feed.discovery_only,
            },
        )
    except FetchError as exc:
        return [], SourceError(source=feed.name, error=str(exc))
    except Exception as exc:  # a bad feed must never fail the tool
        return [], SourceError(source=feed.name, error=f"{type(exc).__name__}: {exc}")
    return items, None


async def get_tech_news(
    fetcher: Fetcher,
    *,
    category: str | None = None,
    subcategory: str | None = None,
    hours: int = 240,
    limit: int = 40,
    per_feed: int = 5,
    now: datetime | None = None,
) -> NewsResult:
    _validate(category, subcategory, hours, limit, per_feed)
    moment = now or datetime.now(timezone.utc)
    selected: list[Feed]
    skipped: list[str]
    if category == ALL_CATEGORIES:
        selected, skipped = sources.feeds_for(None, None), []
    else:
        selected, skipped = _select(sources.feeds_for(category, subcategory))

    outcomes = await asyncio.gather(*(_gather_one(fetcher, feed) for feed in selected))

    items: list[Item] = []
    errors: list[SourceError] = []
    for feed_items, error in outcomes:
        if error:
            errors.append(error)
            continue
        newest_first = make_result(feed_items, [])["items"]
        items.extend([i for i in newest_first if within_hours(i, hours, moment)][:per_feed])

    merged = make_result(items, errors)
    # `limit` caps dated items; undated ones sort last and would otherwise be cut without
    # a trace. Each feed already contributes at most `per_feed` of them.
    dated = [i for i in merged["items"] if i["published_at"]]
    undated = [i for i in merged["items"] if not i["published_at"]]
    return NewsResult(
        items=dated[:limit] + undated,
        errors=merged["errors"],
        fetched_at=merged["fetched_at"],
        truncated=bool(skipped),
        skipped_subcategories=skipped,
    )
