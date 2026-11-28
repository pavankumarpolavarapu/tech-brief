import json
from datetime import datetime, timezone
from email.utils import format_datetime

import httpx
import pytest

from tech_brief import sources
from tech_brief.gather.models_hf import get_model_releases
from tech_brief.sources import Feed, Sitemap

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
HF = "https://huggingface.co/api/models"
SITEMAP_URL = "https://vendor.test/sitemap.xml"


def models(*rows: tuple[str, str]) -> httpx.Response:
    body = [{"id": i, "createdAt": c, "pipeline_tag": "text-generation"} for i, c in rows]
    return httpx.Response(200, content=json.dumps(body).encode())


def labs_feed(monkeypatch) -> str:
    url = "https://lab.test/rss"
    monkeypatch.setattr(
        sources, "FEEDS", (Feed("Lab", url, "ai-ml", "labs", official=True, authority="official"),)
    )
    return url


@pytest.fixture(autouse=True)
def isolated_sources(monkeypatch):
    monkeypatch.setattr(sources, "FEEDS", ())
    monkeypatch.setattr(sources, "MODEL_ORGS", ())
    monkeypatch.setattr(sources, "SITEMAPS", ())
    monkeypatch.setattr(sources, "MODEL_CHANGELOGS", ())


async def test_hf_org_models_become_official_open_weights_items(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "MODEL_ORGS", (("Acme", "acme"),))
    fetcher = make_fetcher({HF: models(("acme/m1", "2026-11-25T10:00:00.000Z"))})
    result = await get_model_releases(fetcher, now=NOW)
    item = result["items"][0]
    assert item["title"] == "acme/m1"
    assert item["url"] == "https://huggingface.co/acme/m1"
    assert item["published_at"] == "2026-11-25T10:00:00Z"
    assert item["official"] is True
    assert item["source"] == "Acme · Hugging Face"
    assert item["extra"] == {"release_kind": "open-weights", "model_id": "acme/m1", "org": "Acme"}
    params = fetcher.requests[0].url.params
    assert (params["author"], params["sort"], params["direction"]) == ("acme", "createdAt", "-1")


async def test_at_most_two_models_per_org_and_old_ones_dropped(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "MODEL_ORGS", (("Acme", "acme"),))
    fetcher = make_fetcher(
        {
            HF: models(
                ("acme/new1", "2026-11-25T10:00:00.000Z"),
                ("acme/new2", "2026-11-24T10:00:00.000Z"),
                ("acme/new3", "2026-11-23T10:00:00.000Z"),
                ("acme/old", "2026-01-01T10:00:00.000Z"),
            )
        }
    )
    result = await get_model_releases(fetcher, now=NOW)
    assert [i["title"] for i in result["items"]] == ["acme/new1", "acme/new2"]


async def test_one_org_failing_is_named_and_others_returned(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "MODEL_ORGS", (("Broken", "broken"), ("Acme", "acme")))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["author"] == "broken":
            return httpx.Response(500, content=b"boom")
        return models(("acme/m1", "2026-11-25T10:00:00.000Z"))

    result = await get_model_releases(make_fetcher({HF: handler}), now=NOW)
    assert [i["title"] for i in result["items"]] == ["acme/m1"]
    assert result["errors"][0]["source"] == "Broken · Hugging Face"
    assert result["errors"][0]["error"].startswith("500")


async def test_release_kind_only_set_for_hf_orgs_not_keyword_guessed(monkeypatch, make_fetcher):
    url = labs_feed(monkeypatch)
    date = format_datetime(datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc))
    feed = (
        "<rss version='2.0'><channel><item><title>Introducing GPT-9</title>"
        f"<link>https://lab.test/gpt-9</link><pubDate>{date}</pubDate></item></channel></rss>"
    )
    result = await get_model_releases(
        make_fetcher({url: httpx.Response(200, content=feed.encode())}), now=NOW
    )
    item = result["items"][0]
    assert item["title"] == "Introducing GPT-9"
    assert item["official"] is True
    assert "release_kind" not in item["extra"]
    assert "model_id" not in item["extra"]


async def test_sitemap_filters_by_include_paths_and_lastmod(monkeypatch, make_fetcher):
    monkeypatch.setattr(
        sources, "SITEMAPS", (Sitemap("Vendor", SITEMAP_URL, ("/news/", "/research/")),)
    )
    body = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://vendor.test/news/new-model-launch</loc><lastmod>2026-11-25</lastmod></url>
      <url><loc>https://vendor.test/news/old-news</loc><lastmod>2026-01-01</lastmod></url>
      <url><loc>https://vendor.test/careers/engineer</loc><lastmod>2026-11-25</lastmod></url>
      <url><loc>https://vendor.test/research/another-paper</loc>
           <lastmod>2026-11-24T10:00:00.000Z</lastmod></url>
    </urlset>"""
    result = await get_model_releases(
        make_fetcher({SITEMAP_URL: httpx.Response(200, content=body.encode())}), now=NOW
    )
    assert [i["title"] for i in result["items"]] == ["new model launch", "another paper"]
    first = result["items"][0]
    assert first["url"] == "https://vendor.test/news/new-model-launch"
    assert first["date_precision"] == "day"
    assert first["official"] is True
    assert first["source"] == "Vendor"
    assert first["extra"] == {"title_from_slug": True}


async def test_trending_models_are_not_included_here(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "MODEL_ORGS", (("Acme", "acme"),))
    fetcher = make_fetcher({HF: models(("acme/m1", "2026-11-25T10:00:00.000Z"))})
    await get_model_releases(fetcher, now=NOW)
    assert all(r.url.params["sort"] != "trendingScore" for r in fetcher.requests)


async def test_hours_must_be_positive(make_fetcher):
    with pytest.raises(ValueError, match="positive"):
        await get_model_releases(make_fetcher({}), hours=0, now=NOW)


async def test_html_page_instead_of_sitemap_is_a_named_error(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "SITEMAPS", (Sitemap("Vendor", SITEMAP_URL, ("/news/",)),))
    page = httpx.Response(200, content=b"<html><body>Please enable JavaScript</body></html>")
    result = await get_model_releases(make_fetcher({SITEMAP_URL: page}), now=NOW)
    assert result["items"] == []
    assert result["errors"][0]["source"] == "Vendor Sitemap"
    assert "not a sitemap" in result["errors"][0]["error"]


async def test_sitemap_with_no_urls_under_the_include_paths_is_a_named_error(
    monkeypatch, make_fetcher
):
    monkeypatch.setattr(sources, "SITEMAPS", (Sitemap("Vendor", SITEMAP_URL, ("/news/",)),))
    body = (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://vendor.test/careers/x</loc><lastmod>2026-11-25</lastmod></url></urlset>"
    )
    result = await get_model_releases(
        make_fetcher({SITEMAP_URL: httpx.Response(200, content=body.encode())}), now=NOW
    )
    assert "no URLs under" in result["errors"][0]["error"]


async def test_sitemap_entries_that_are_only_old_are_not_an_error(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "SITEMAPS", (Sitemap("Vendor", SITEMAP_URL, ("/news/",)),))
    body = (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://vendor.test/news/old</loc><lastmod>2026-01-01</lastmod></url></urlset>"
    )
    result = await get_model_releases(
        make_fetcher({SITEMAP_URL: httpx.Response(200, content=body.encode())}), now=NOW
    )
    assert result["items"] == [] and result["errors"] == []


@pytest.mark.parametrize("hours", [10**8, 24 * 365 * 5 + 1])
async def test_absurd_hours_is_a_value_error_not_an_overflow(make_fetcher, hours):
    with pytest.raises(ValueError, match="at most"):
        await get_model_releases(make_fetcher({}), hours=hours, now=NOW)


async def test_non_string_json_fields_do_not_fail_the_tool(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "MODEL_ORGS", (("Odd", "odd"), ("Acme", "acme")))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["author"] == "odd":
            return httpx.Response(
                200, json=[{"id": 7, "createdAt": 123}, {"id": ["x"], "createdAt": None}]
            )
        return models(("acme/m1", "2026-11-25T10:00:00.000Z"))

    result = await get_model_releases(make_fetcher({HF: handler}), now=NOW)
    assert "acme/m1" in [i["title"] for i in result["items"]]
