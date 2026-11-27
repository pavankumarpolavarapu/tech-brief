import inspect
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from tech_brief.http import Fetcher

Route = httpx.Response | Callable[[httpx.Request], httpx.Response | Awaitable[httpx.Response]]


@pytest.fixture
async def make_fetcher():
    """Build a Fetcher backed by httpx.MockTransport.

    `routes` maps a full URL (with query) or a URL without query to a Response or a handler.
    An unmatched URL fails the test. The returned fetcher has a `.requests` list.
    """
    created: list[Fetcher] = []

    def _make(routes: dict[str, Route], **kwargs: Any) -> Fetcher:
        requests: list[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            full = str(request.url)
            base = full.split("?", 1)[0]
            route = routes.get(full, routes.get(base))
            if route is None:
                raise AssertionError(f"unexpected request: {full}")
            if isinstance(route, httpx.Response):
                return httpx.Response(
                    route.status_code, headers=route.headers, content=route.content
                )
            result = route(request)
            if inspect.isawaitable(result):
                result = await result
            return result

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
        fetcher = Fetcher(client=client, **kwargs)
        fetcher.requests = requests  # type: ignore[attr-defined]
        created.append(fetcher)
        return fetcher

    yield _make
    for fetcher in created:
        await fetcher.aclose()
