from pathlib import Path

import httpx
import pytest

from tech_brief.gather.papers import GROUP_QUERIES, get_papers

ARXIV = "https://export.arxiv.org/api/query"
BODY = (Path(__file__).parent / "fixtures" / "arxiv.xml").read_bytes()


def ok() -> httpx.Response:
    return httpx.Response(200, content=BODY)


async def test_default_group_is_ai_only(make_fetcher):
    fetcher = make_fetcher({ARXIV: ok()})
    result = await get_papers(fetcher)
    assert len(fetcher.requests) == 1
    params = fetcher.requests[0].url.params
    assert params["search_query"] == "cat:cs.AI OR cat:cs.CL OR cat:cs.LG"
    assert params["sortBy"] == "submittedDate"
    assert params["sortOrder"] == "descending"
    assert params["max_results"] == "10"
    first = result["items"][0]
    assert first["title"] == "Invariance of log plurigenera in families"
    assert first["url"] == "http://arxiv.org/abs/2611.00001v1"
    assert first["raw_summary"] == "We prove a deformation result."
    assert first["official"] is False
    assert first["extra"] == {"group": "ai"}


async def test_math_and_physics_groups_make_one_request_each(make_fetcher):
    fetcher = make_fetcher({ARXIV: ok()})
    await get_papers(fetcher, groups=["math", "physics"], limit=3)
    queries = [r.url.params["search_query"] for r in fetcher.requests]
    assert queries == [GROUP_QUERIES["math"], GROUP_QUERIES["physics"]]
    assert queries == ["cat:math.*", "cat:physics.* OR cat:quant-ph"]
    assert all(r.url.params["max_results"] == "3" for r in fetcher.requests)


async def test_query_overrides_groups(make_fetcher):
    fetcher = make_fetcher({ARXIV: ok()})
    result = await get_papers(fetcher, groups=["math"], query="cat:cs.CR")
    assert [r.url.params["search_query"] for r in fetcher.requests] == ["cat:cs.CR"]
    assert result["items"][0]["extra"] == {"group": "query"}


async def test_unknown_group_raises_value_error_listing_names(make_fetcher):
    with pytest.raises(ValueError, match="ai.*math.*physics.*stats"):
        await get_papers(make_fetcher({}), groups=["biology"])


@pytest.mark.parametrize("limit", [0, -5])
async def test_limit_must_be_positive(make_fetcher, limit):
    with pytest.raises(ValueError, match="positive"):
        await get_papers(make_fetcher({}), limit=limit)


async def test_one_group_failing_is_named_and_others_returned(make_fetcher):
    def handler(request: httpx.Request) -> httpx.Response:
        if "math" in request.url.params["search_query"]:
            return httpx.Response(429, content=b"slow down")
        return ok()

    fetcher = make_fetcher({ARXIV: handler})
    result = await get_papers(fetcher, groups=["math", "physics"])
    assert result["errors"][0]["source"] == "arXiv · math"
    assert result["errors"][0]["error"].startswith("429")
    assert {i["extra"]["group"] for i in result["items"]} == {"physics"}
