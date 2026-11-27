from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from tech_brief.gather.github import get_github_releases, get_trending_repos

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
API = "https://api.github.com/repos/{}/releases/latest"


def release_response(name: str = "release_latest.json") -> httpx.Response:
    return httpx.Response(200, content=(FIXTURES / name).read_bytes())


async def test_latest_stable_release_becomes_item(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = make_fetcher({API.format("o/r"): release_response()})
    result = await get_github_releases(fetcher, repos=["o/r"], hours=240, now=NOW)
    assert len(result["items"]) == 1
    item = result["items"][0]
    assert item["title"] == "o/r Version 1.2.0"
    assert item["url"] == "https://github.com/o/r/releases/tag/v1.2.0"
    assert item["published_at"] == "2026-11-25T10:00:00Z"
    assert item["official"] is True
    assert item["extra"] == {"repo": "o/r", "tag": "v1.2.0"}
    assert item["raw_summary"].startswith("What's new")


async def test_release_older_than_hours_is_dropped_without_error(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = make_fetcher({API.format("o/r"): release_response("release_old.json")})
    result = await get_github_releases(fetcher, repos=["o/r"], hours=240, now=NOW)
    assert result["items"] == [] and result["errors"] == []


async def test_prerelease_in_response_is_skipped(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = make_fetcher({API.format("o/r"): release_response("release_prerelease.json")})
    result = await get_github_releases(fetcher, repos=["o/r"], now=NOW)
    assert result["items"] == []


async def test_repo_without_stable_release_is_a_named_error(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = make_fetcher({API.format("o/r"): httpx.Response(404, content=b"{}")})
    result = await get_github_releases(fetcher, repos=["o/r"], now=NOW)
    assert result["errors"][0]["source"] == "GitHub Release · o/r"
    assert "no stable release" in result["errors"][0]["error"]


async def test_rate_limit_403_is_named_error_and_other_repos_returned(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = make_fetcher(
        {
            API.format("a/limited"): httpx.Response(403, content=b"rate limit exceeded"),
            API.format("o/r"): release_response(),
        }
    )
    result = await get_github_releases(fetcher, repos=["a/limited", "o/r"], now=NOW)
    assert len(result["items"]) == 1
    assert result["errors"][0]["source"] == "GitHub Release · a/limited"
    assert result["errors"][0]["error"].startswith("403")
    assert "GITHUB_TOKEN" in result["errors"][0]["error"]


async def test_github_token_env_adds_authorization_header(make_fetcher, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t0k")
    fetcher = make_fetcher({API.format("o/r"): release_response()})
    await get_github_releases(fetcher, repos=["o/r"], now=NOW)
    assert fetcher.requests[0].headers["authorization"] == "Bearer t0k"


async def test_no_authorization_header_without_token(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetcher = make_fetcher({API.format("o/r"): release_response()})
    await get_github_releases(fetcher, repos=["o/r"], now=NOW)
    assert "authorization" not in fetcher.requests[0].headers


@pytest.mark.parametrize("bad", ["justname", "a/b/c", "a b/c", "../etc/passwd", ""])
async def test_invalid_repo_name_raises_value_error(make_fetcher, bad):
    with pytest.raises(ValueError, match="owner/repo"):
        await get_github_releases(make_fetcher({}), repos=[bad], now=NOW)


async def test_default_repos_come_from_registry(make_fetcher, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    from tech_brief.sources import GITHUB_RELEASE_REPOS

    fetcher = make_fetcher(
        {API.format(r): httpx.Response(200, json=[]) for r in GITHUB_RELEASE_REPOS}
    )
    await get_github_releases(fetcher, now=NOW)
    assert len(fetcher.requests) == len(GITHUB_RELEASE_REPOS) == 4


async def test_trending_parses_repo_stars_today_language(make_fetcher):
    page = httpx.Response(200, content=(FIXTURES / "trending.html").read_bytes())
    fetcher = make_fetcher({"https://github.com/trending": page})
    result = await get_trending_repos(fetcher, since="daily")
    first, second = result["items"]
    assert first["title"] == "alice/claude-tools"
    assert first["url"] == "https://github.com/alice/claude-tools"
    assert first["raw_summary"] == "A toolkit for agents."
    assert first["official"] is False
    assert first["extra"] == {
        "signal": "popularity",
        "stars_today": 1597,
        "stars": 24552,
        "language": "Python",
    }
    assert second["title"] == "bob/bare-repo"
    assert second["extra"]["stars_today"] is None
    assert second["extra"]["language"] is None
    assert fetcher.requests[0].url.params["since"] == "daily"


async def test_trending_language_goes_in_the_path(make_fetcher):
    page = httpx.Response(200, content=(FIXTURES / "trending.html").read_bytes())
    fetcher = make_fetcher({"https://github.com/trending/python": page})
    await get_trending_repos(fetcher, since="weekly", language="Python")
    assert fetcher.requests[0].url.path == "/trending/python"


async def test_trending_markup_change_returns_named_error_not_exception(make_fetcher):
    page = httpx.Response(200, content=b"<html><body><div>new layout</div></body></html>")
    fetcher = make_fetcher({"https://github.com/trending": page})
    result = await get_trending_repos(fetcher)
    assert result["items"] == []
    assert result["errors"][0]["source"] == "GitHub Trending"


async def test_trending_invalid_since_raises(make_fetcher):
    with pytest.raises(ValueError, match="since"):
        await get_trending_repos(make_fetcher({}), since="yearly")  # type: ignore[arg-type]


async def test_absurd_hours_is_a_value_error_not_an_overflow(make_fetcher):
    with pytest.raises(ValueError, match="at most"):
        await get_github_releases(make_fetcher({}), repos=["o/r"], hours=10**8, now=NOW)


async def test_non_string_json_fields_become_a_named_error_or_item_never_an_exception(
    make_fetcher, monkeypatch
):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    odd = {
        "tag_name": 5,
        "name": ["x"],
        "draft": False,
        "prerelease": False,
        "published_at": 123,
        "html_url": "https://github.com/a/b/releases/tag/5",
        "body": 99,
    }
    fetcher = make_fetcher(
        {API.format("a/b"): httpx.Response(200, json=odd), API.format("o/r"): release_response()}
    )
    result = await get_github_releases(fetcher, repos=["a/b", "o/r"], now=NOW)
    assert any(i["extra"]["repo"] == "o/r" for i in result["items"])
