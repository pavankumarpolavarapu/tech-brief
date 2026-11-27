import asyncio

import httpx
import pytest

from tech_brief.http import MAX_BODY_BYTES, USER_AGENT, FetchError, default_fetcher

URL = "https://example.com/feed.xml"


async def test_get_bytes_returns_body_and_sets_user_agent(make_fetcher):
    fetcher = make_fetcher({URL: httpx.Response(200, content=b"hello")})
    assert await fetcher.get_bytes(URL) == b"hello"
    assert fetcher.requests[0].headers["user-agent"] == USER_AGENT


async def test_fetch_exposes_content_type_and_final_url(make_fetcher):
    redirect = httpx.Response(302, headers={"location": "https://example.com/final"})
    final = httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=b"x")
    fetcher = make_fetcher({URL: redirect, "https://example.com/final": final})
    fetched = await fetcher.fetch(URL)
    assert fetched.content_type == "text/html; charset=utf-8"
    assert fetched.final_url == "https://example.com/final"
    assert fetched.body == b"x"


async def test_get_text_and_get_json(make_fetcher):
    fetcher = make_fetcher(
        {
            "https://example.com/t": httpx.Response(200, content="héllo".encode()),
            "https://example.com/j": httpx.Response(200, json={"a": 1}),
        }
    )
    assert await fetcher.get_text("https://example.com/t") == "héllo"
    assert await fetcher.get_json("https://example.com/j") == {"a": 1}


async def test_cache_hit_within_ttl_makes_one_request(make_fetcher):
    now = [1000.0]
    fetcher = make_fetcher(
        {URL: httpx.Response(200, content=b"one")}, ttl=600, clock=lambda: now[0]
    )
    assert await fetcher.get_bytes(URL) == b"one"
    now[0] += 599
    assert await fetcher.get_bytes(URL) == b"one"
    assert len(fetcher.requests) == 1


async def test_params_are_part_of_the_cache_key(make_fetcher):
    fetcher = make_fetcher({URL: httpx.Response(200, content=b"x")})
    await fetcher.get_bytes(URL, params={"q": "a"})
    await fetcher.get_bytes(URL, params={"q": "b"})
    assert len(fetcher.requests) == 2


async def test_expired_entry_sends_if_none_match_and_reuses_body_on_304(make_fetcher):
    now = [0.0]
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, headers={"etag": '"abc"'}, content=b"cached body")
        assert request.headers["if-none-match"] == '"abc"'
        return httpx.Response(304)

    fetcher = make_fetcher({URL: handler}, ttl=60, clock=lambda: now[0])
    assert await fetcher.get_bytes(URL) == b"cached body"
    now[0] += 61
    assert await fetcher.get_bytes(URL) == b"cached body"
    assert len(calls) == 2
    now[0] += 30  # refreshed by the 304, so still fresh
    await fetcher.get_bytes(URL)
    assert len(calls) == 2


async def test_4xx_raises_fetcherror_without_retry(make_fetcher):
    fetcher = make_fetcher({URL: httpx.Response(429, content=b"slow down")})
    with pytest.raises(FetchError) as err:
        await fetcher.get_bytes(URL)
    assert str(err.value).startswith("429")
    assert len(fetcher.requests) == 1


async def test_timeout_becomes_fetcherror(make_fetcher):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    fetcher = make_fetcher({URL: handler})
    with pytest.raises(FetchError) as err:
        await fetcher.get_bytes(URL)
    assert str(err.value).startswith("ReadTimeout")


async def test_body_over_2mb_is_rejected(make_fetcher):
    fetcher = make_fetcher({URL: httpx.Response(200, content=b"x" * (MAX_BODY_BYTES + 1))})
    with pytest.raises(FetchError, match="too large"):
        await fetcher.get_bytes(URL)


async def test_failures_are_not_cached(make_fetcher):
    fetcher = make_fetcher({URL: httpx.Response(500)})
    for _ in range(2):
        with pytest.raises(FetchError):
            await fetcher.get_bytes(URL)
    assert len(fetcher.requests) == 2


async def test_concurrency_never_exceeds_limit(make_fetcher):
    in_flight = 0
    peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return httpx.Response(200, content=b"ok")

    routes = {f"https://example.com/{i}": handler for i in range(10)}
    fetcher = make_fetcher(routes, concurrency=3)
    await asyncio.gather(*(fetcher.get_bytes(u) for u in routes))
    assert peak == 3


def test_default_fetcher_is_a_singleton():
    assert default_fetcher() is default_fetcher()


async def test_larger_max_bytes_override_allows_big_bodies(make_fetcher):
    big = httpx.Response(200, content=b"x" * 3_000_000)
    fetcher = make_fetcher({URL: big})
    with pytest.raises(FetchError, match="too large"):
        await fetcher.fetch(URL)
    fetched = await fetcher.fetch(URL, max_bytes=4_000_000)
    assert len(fetched.body) == 3_000_000


async def test_cache_evicts_oldest_entries_beyond_the_limit(make_fetcher):
    routes = {f"https://example.com/{i}": httpx.Response(200, content=b"x") for i in range(3)}
    fetcher = make_fetcher(routes, max_cache_entries=2)
    for url in routes:
        await fetcher.get_bytes(url)
    assert len(fetcher.requests) == 3
    await fetcher.get_bytes("https://example.com/2")  # newest: still cached
    assert len(fetcher.requests) == 3
    await fetcher.get_bytes("https://example.com/0")  # oldest: evicted, refetched
    assert len(fetcher.requests) == 4
