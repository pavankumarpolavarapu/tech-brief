"""Hugging Face model signals."""

from typing import Any

from tech_brief.http import Fetcher, FetchError
from tech_brief.models import Item, Result, SourceError, make_item, make_result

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
