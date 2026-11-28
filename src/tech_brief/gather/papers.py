"""Recent arXiv papers by named group or custom query."""

from collections.abc import Sequence

from tech_brief.feeds import parse_feed
from tech_brief.http import Fetcher, FetchError
from tech_brief.models import Item, Result, SourceError, make_result

ARXIV_API = "https://export.arxiv.org/api/query"

GROUP_QUERIES = {
    "ai": "cat:cs.AI OR cat:cs.CL OR cat:cs.LG",
    "math": "cat:math.*",
    "physics": "cat:physics.* OR cat:quant-ph",
    "stats": "cat:stat.*",
}


async def get_papers(
    fetcher: Fetcher,
    *,
    groups: Sequence[str] | None = None,
    query: str | None = None,
    limit: int = 10,
) -> Result:
    """Newest submissions first. `limit` applies per group; `query` overrides `groups`."""
    if limit <= 0:
        raise ValueError(f"limit must be a positive integer, got {limit}")
    if query is not None:
        plan = [("query", query)]
    else:
        chosen = list(groups) if groups is not None else ["ai"]
        unknown = [g for g in chosen if g not in GROUP_QUERIES]
        if unknown:
            raise ValueError(f"unknown group(s) {unknown}; valid: {list(GROUP_QUERIES)}")
        plan = [(g, GROUP_QUERIES[g]) for g in chosen]

    items: list[Item] = []
    errors: list[SourceError] = []
    for group, search in plan:  # one at a time: arXiv asks clients not to parallelise
        try:
            body = await fetcher.get_bytes(
                ARXIV_API,
                params={
                    "search_query": search,
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                    "max_results": limit,
                },
            )
            items.extend(parse_feed(body, source="arXiv", extra={"group": group}))
        except (FetchError, ValueError) as exc:
            errors.append(SourceError(source=f"arXiv · {group}", error=str(exc)))
    return make_result(items, errors)
