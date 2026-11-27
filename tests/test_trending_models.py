from pathlib import Path

import httpx
import pytest

from tech_brief.gather.models_hf import get_trending_models

HF = "https://huggingface.co/api/models"
BODY = (Path(__file__).parent / "fixtures" / "hf_trending.json").read_bytes()


async def test_trending_models_maps_fields_and_query(make_fetcher):
    fetcher = make_fetcher({HF: httpx.Response(200, content=BODY)})
    result = await get_trending_models(fetcher, limit=5)
    params = fetcher.requests[0].url.params
    assert params["sort"] == "trendingScore"
    assert params["direction"] == "-1"
    assert params["limit"] == "5"
    first, second = result["items"]
    assert first["title"] == "acme/tiny-llm"
    assert first["url"] == "https://huggingface.co/acme/tiny-llm"
    assert first["source"] == "Hugging Face Trending"
    assert first["published_at"] == "2026-11-24T10:00:00Z"
    assert first["extra"] == {
        "signal": "popularity",
        "likes": 321,
        "pipeline_tag": "text-generation",
        "trending_score": 87,
    }
    assert second["extra"]["pipeline_tag"] is None


async def test_trending_models_never_marked_official(make_fetcher):
    fetcher = make_fetcher({HF: httpx.Response(200, content=BODY)})
    result = await get_trending_models(fetcher)
    assert all(item["official"] is False for item in result["items"])


@pytest.mark.parametrize("body", [b"not json", b'{"error": "nope"}'])
async def test_bad_response_is_a_named_error_not_an_exception(make_fetcher, body):
    fetcher = make_fetcher({HF: httpx.Response(200, content=body)})
    result = await get_trending_models(fetcher)
    assert result["items"] == []
    assert result["errors"][0]["source"] == "Hugging Face Trending"


async def test_limit_must_be_positive(make_fetcher):
    with pytest.raises(ValueError, match="positive"):
        await get_trending_models(make_fetcher({}), limit=0)
