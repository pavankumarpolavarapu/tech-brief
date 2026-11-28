from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from tech_brief import sources
from tech_brief.gather.changelogs import (
    fetch_changelog_releases,
    parse_mistral_changelog,
    parse_qwen_changelog,
)
from tech_brief.gather.models_hf import get_model_releases

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
MISTRAL_URL = "https://docs.mistral.ai/resources/changelogs"
QWEN_URL = "https://docs.qwencloud.com/changelog/models"


def page(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf8")


def test_mistral_parser_extracts_model_entries_with_release_note_urls():
    items = parse_mistral_changelog(page("mistral_changelog.html"), source_url=MISTRAL_URL)
    titles = [i["title"] for i in items]
    assert "Z.ai GLM 5.3 Flash available on the API" in titles
    assert "Voxtral 3 audio model family released in Public Preview" in titles
    assert "Mistral Large 4 available in Public Preview" in titles
    assert "Managed search index: a managed vector index for agents and workflows" not in titles
    glm = next(i for i in items if i["title"].startswith("Z.ai GLM 5.3"))
    assert (
        glm["url"]
        == "https://docs.mistral.ai/resources/release-note/2026-10-22-zai-glm-5-3-flash-release"
    )
    assert glm["published_at"] == "2026-10-22"
    assert glm["date_precision"] == "day"
    assert glm["official"] is True
    assert glm["source"] == "Mistral AI Changelog"
    assert glm["extra"] == {"release_kind": "changelog"}


def test_mistral_parser_skips_deprecation_notices_even_when_tagged_models():
    html = page("mistral_changelog.html")
    assert "Deprecation notice: OCR 4.0" in html  # the real page carries these
    items = parse_mistral_changelog(html, source_url=MISTRAL_URL)
    assert not any("deprecation" in i["title"].lower() for i in items)


def test_qwen_parser_only_includes_configured_prefixes():
    items = parse_qwen_changelog(
        page("qwen_changelog.html"), source_url=QWEN_URL, include_prefixes=("qwen", "wan")
    )
    titles = [i["title"] for i in items]
    assert "qwen-audio-3.1-live" in titles
    assert "qwen4-max" in titles
    assert "decision-model" not in titles
    assert not any(t.startswith("mindlab") for t in titles)


def test_qwen_parser_dates_use_month_day_year_headings_and_section_anchors():
    items = parse_qwen_changelog(
        page("qwen_changelog.html"), source_url=QWEN_URL, include_prefixes=("qwen",)
    )
    audio = next(i for i in items if i["title"] == "qwen-audio-3.1-live")
    assert audio["published_at"] == "2026-11-23"
    assert audio["date_precision"] == "day"
    assert audio["url"] == f"{QWEN_URL}#november-23-2026"
    assert audio["raw_summary"].startswith("The model supports real-time voice conversations.")
    assert audio["official"] is True
    assert audio["source"] == "QwenCloud Changelog"
    assert audio["extra"] == {"release_kind": "changelog", "model_id": "qwen-audio-3.1-live"}


def test_qwen_parser_skips_retirement_notices():
    items = parse_qwen_changelog(
        page("qwen_changelog.html"), source_url=QWEN_URL, include_prefixes=("qwen",)
    )
    assert not any(i["title"].endswith("retired") for i in items)


@pytest.mark.parametrize("junk", ["<html><body>nothing here</body></html>", "<p>x</p>"])
def test_parsers_return_empty_list_on_unrecognised_markup(junk):
    assert parse_mistral_changelog(junk, source_url=MISTRAL_URL) == []
    assert parse_qwen_changelog(junk, source_url=QWEN_URL, include_prefixes=("qwen",)) == []


def routes(mistral: httpx.Response | None = None, qwen: httpx.Response | None = None):
    return {
        MISTRAL_URL: mistral
        or httpx.Response(200, content=page("mistral_changelog.html").encode()),
        QWEN_URL: qwen or httpx.Response(200, content=page("qwen_changelog.html").encode()),
    }


async def test_fetch_filters_by_hours_and_caps_per_source(make_fetcher):
    fetcher = make_fetcher(routes())
    items, errors = await fetch_changelog_releases(fetcher, 336, now=NOW)
    assert errors == []
    assert {i["source"] for i in items} == {"QwenCloud Changelog"}  # Mistral's are from October
    assert all(i["published_at"] >= "2026-11-12" for i in items)
    items, _ = await fetch_changelog_releases(fetcher, 24 * 90, now=NOW)
    assert {i["source"] for i in items} == {"QwenCloud Changelog", "Mistral AI Changelog"}
    assert sum(i["source"] == "Mistral AI Changelog" for i in items) <= 5


async def test_changelog_failure_is_named_error_and_does_not_fail_get_model_releases(
    monkeypatch, make_fetcher
):
    monkeypatch.setattr(sources, "FEEDS", ())
    monkeypatch.setattr(sources, "MODEL_ORGS", ())
    monkeypatch.setattr(sources, "SITEMAPS", ())
    fetcher = make_fetcher(
        routes(
            mistral=httpx.Response(500, content=b"boom"),
            qwen=httpx.Response(200, content=b"<html></html>"),
        )
    )
    result = await get_model_releases(fetcher, now=NOW)
    assert result["items"] == []
    by_source = {e["source"]: e["error"] for e in result["errors"]}
    assert by_source["Mistral AI Changelog"].startswith("500")
    assert "markup not recognised" in by_source["QwenCloud Changelog"]  # an empty page is a failure


def test_registry_lists_both_changelogs():
    names = {c.name: c for c in sources.MODEL_CHANGELOGS}
    assert names["Mistral AI"].parser == "mistral"
    assert names["QwenCloud"].include_prefixes == ("qwen", "wan")


async def test_qwen_items_sharing_one_page_url_are_not_collapsed(make_fetcher):
    items, errors = await fetch_changelog_releases(make_fetcher(routes()), 336, now=NOW)
    assert errors == []
    qwen = [(i["title"], i["published_at"]) for i in items if i["source"] == "QwenCloud Changelog"]
    assert qwen == [
        ("qwen-audio-3.1-live", "2026-11-23"),
        ("qwen4-max", "2026-11-20"),
        ("qwen4-max", "2026-11-16"),
    ]


async def test_get_model_releases_does_not_collapse_qwen_either(monkeypatch, make_fetcher):
    monkeypatch.setattr(sources, "FEEDS", ())
    monkeypatch.setattr(sources, "MODEL_ORGS", ())
    monkeypatch.setattr(sources, "SITEMAPS", ())
    result = await get_model_releases(make_fetcher(routes()), now=NOW)
    assert sum(i["source"] == "QwenCloud Changelog" for i in result["items"]) == 3


@pytest.mark.parametrize("junk", [b"<html><body>redesigned</body></html>", b"<p>x</p>"])
async def test_unrecognised_changelog_markup_is_a_named_error(make_fetcher, junk):
    page = httpx.Response(200, content=junk)
    items, errors = await fetch_changelog_releases(
        make_fetcher(routes(mistral=page, qwen=page)), 336, now=NOW
    )
    assert items == []
    assert {e["source"] for e in errors} == {"Mistral AI Changelog", "QwenCloud Changelog"}
    assert all("markup not recognised" in e["error"] for e in errors)


async def test_entries_that_exist_but_are_outside_the_window_are_not_an_error(make_fetcher):
    items, errors = await fetch_changelog_releases(make_fetcher(routes()), 1, now=NOW)
    assert items == [] and errors == []
