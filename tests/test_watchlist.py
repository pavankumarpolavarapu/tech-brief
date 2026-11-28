from collections import Counter

import httpx
import pytest

from tech_brief import sources
from tech_brief.gather.watchlist import fetch_page, list_watchlist

PAGE = "<html><body><article>" + "<p>word " * 12000 + "</article></body></html>"


def test_registry_counts_and_shape():
    assert Counter(e.kind for e in sources.WATCHLIST) == {
        "model_pages": 19,
        "product_pages": 38,
        "industry": 10,
    }
    assert all(e.url.startswith("https://") for e in sources.WATCHLIST)


def test_list_watchlist_filters_by_kind_and_has_the_expected_keys():
    everything = list_watchlist()
    assert len(everything) == 67
    models = list_watchlist("model_pages")
    assert len(models) == 19 and {e["kind"] for e in models} == {"model_pages"}
    assert set(models[0]) == {"name", "url", "kind", "country", "category"}
    names = {e["name"] for e in everything}
    assert {"Anthropic News", "Claude Code Changelog", "SEC EDGAR"} <= names


def test_list_watchlist_unknown_kind_lists_valid_kinds():
    with pytest.raises(ValueError, match="model_pages.*product_pages.*industry"):
        list_watchlist("nope")


async def test_fetch_page_returns_readable_text_for_watchlist_hosts(make_fetcher):
    url = "https://www.anthropic.com/news"
    fetcher = make_fetcher(
        {url: httpx.Response(200, headers={"content-type": "text/html"}, content=PAGE.encode())}
    )
    result = await fetch_page(fetcher, url=url)
    assert result["url"] == url
    assert result["content"].startswith("word")
    assert result["content_truncated"] is True and len(result["content"]) == 8000


async def test_fetch_page_rejects_url_outside_watchlist_hosts(make_fetcher):
    with pytest.raises(ValueError, match="watchlist"):
        await fetch_page(make_fetcher({}), url="https://evil.example.org/x")
    with pytest.raises(ValueError, match="watchlist"):
        await fetch_page(make_fetcher({}), url="http://169.254.169.254/latest/meta-data")


async def test_fetch_page_rejects_non_http_scheme(make_fetcher):
    with pytest.raises(ValueError, match="http"):
        await fetch_page(make_fetcher({}), url="file:///etc/passwd")


@pytest.mark.parametrize(("asked", "expected"), [(10, 500), (10**9, 50000)])
async def test_max_chars_is_clamped_to_500_50000(make_fetcher, asked, expected):
    url = "https://www.anthropic.com/news"
    fetcher = make_fetcher(
        {url: httpx.Response(200, headers={"content-type": "text/html"}, content=PAGE.encode())}
    )
    result = await fetch_page(fetcher, url=url, max_chars=asked)
    assert len(result["content"]) == expected


def html_page(text: str = PAGE) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html"}, content=text.encode())


async def test_redirect_off_the_allowlist_is_refused_without_a_request(make_fetcher):
    start = "https://www.anthropic.com/news"
    redirect = httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"})
    fetcher = make_fetcher({start: redirect})
    result = await fetch_page(fetcher, url=start)
    assert "refused" in result["content_error"] and "169.254.169.254" in result["content_error"]
    assert len(fetcher.requests) == 1
    assert "content" not in result


async def test_redirect_to_a_canonical_watchlist_host_is_followed_and_reported(make_fetcher):
    start = "https://ai.google.dev/gemini-api/docs/changelog"
    final = "https://aistudio.google.com/docs/changelog"
    fetcher = make_fetcher(
        {start: httpx.Response(301, headers={"location": final}), final: html_page()}
    )
    result = await fetch_page(fetcher, url=start)
    assert result["content"].startswith("word")
    assert result["url"] == start and result["final_url"] == final


async def test_relative_redirect_is_resolved_against_the_current_url(make_fetcher):
    start = "https://www.anthropic.com/news"
    fetcher = make_fetcher(
        {
            start: httpx.Response(302, headers={"location": "/news/"}),
            "https://www.anthropic.com/news/": html_page(),
        }
    )
    result = await fetch_page(fetcher, url=start)
    assert result["final_url"] == "https://www.anthropic.com/news/"


async def test_redirect_loop_is_a_named_error(make_fetcher):
    start = "https://www.anthropic.com/news"
    fetcher = make_fetcher({start: httpx.Response(302, headers={"location": start})})
    result = await fetch_page(fetcher, url=start)
    assert "too many redirects" in result["content_error"]
