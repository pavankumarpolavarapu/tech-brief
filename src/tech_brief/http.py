"""Shared HTTP layer: bounded concurrency, TTL cache, conditional GET, no retries."""

import asyncio
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import httpx

USER_AGENT = "Mozilla/5.0 (compatible; tech-brief/0.1)"
MAX_BODY_BYTES = 2_000_000

_CHARSET = re.compile(r"charset=([\w.-]+)", re.IGNORECASE)


class FetchError(Exception):
    """A request failed. The message is '<status or exception name>: <detail>'."""


@dataclass(frozen=True)
class Fetched:
    body: bytes
    content_type: str
    final_url: str
    redirect_to: str | None = None  # set only when fetched with follow_redirects=False

    def text(self) -> str:
        """Decode with the declared charset (utf-8 if absent or unknown), replacing errors."""
        match = _CHARSET.search(self.content_type)
        try:
            return self.body.decode(match.group(1) if match else "utf-8", errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


@dataclass
class _Entry:
    fetched: Fetched
    stored_at: float
    etag: str | None
    last_modified: str | None


_CacheKey = tuple[str, tuple[tuple[str, str], ...]]


class Fetcher:
    """One shared client. Never retries; 4xx/5xx and transport errors raise FetchError."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        ttl: float = 600.0,
        concurrency: int = 8,
        timeout: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
        max_cache_entries: int = 256,
    ) -> None:
        self._client = client or httpx.AsyncClient(follow_redirects=True)
        self._ttl = ttl
        self._timeout = timeout
        self._clock = clock
        self._max_cache_entries = max_cache_entries
        self._semaphore = asyncio.Semaphore(concurrency)
        self._cache: dict[_CacheKey, _Entry] = {}

    async def fetch(
        self,
        url: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
        max_bytes: int = MAX_BODY_BYTES,
        follow_redirects: bool = True,
    ) -> Fetched:
        key: _CacheKey = (url, tuple(sorted((k, str(v)) for k, v in (params or {}).items())))
        entry = self._cache.get(key)
        if entry and self._clock() - entry.stored_at < self._ttl:
            return entry.fetched

        request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*", **(headers or {})}
        if entry and entry.etag:
            request_headers["If-None-Match"] = entry.etag
        if entry and entry.last_modified:
            request_headers["If-Modified-Since"] = entry.last_modified

        async with self._semaphore:
            try:
                async with self._client.stream(
                    "GET",
                    url,
                    params=params,
                    headers=request_headers,
                    timeout=self._timeout,
                    follow_redirects=follow_redirects,
                ) as response:
                    location = response.headers.get("location")
                    if not follow_redirects and 300 <= response.status_code < 400 and location:
                        return Fetched(
                            b"",
                            response.headers.get("content-type", ""),
                            str(response.url),
                            redirect_to=urljoin(str(response.url), location),
                        )
                    if response.status_code == 304 and entry:
                        entry.stored_at = self._clock()
                        return entry.fetched
                    if response.status_code >= 400:
                        raise FetchError(f"{response.status_code}: {response.reason_phrase}")
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > max_bytes:
                        raise FetchError(f"too large: {declared} bytes")
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError(f"too large: more than {max_bytes} bytes")
                        chunks.append(chunk)
                    fetched = Fetched(
                        body=b"".join(chunks),
                        content_type=response.headers.get("content-type", ""),
                        final_url=str(response.url),
                    )
                    self._cache[key] = _Entry(
                        fetched,
                        self._clock(),
                        response.headers.get("etag"),
                        response.headers.get("last-modified"),
                    )
                    while len(self._cache) > self._max_cache_entries:
                        del self._cache[next(iter(self._cache))]  # oldest first
                    return fetched
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                raise FetchError(f"{type(exc).__name__}: {exc}") from exc

    async def get_bytes(
        self,
        url: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> bytes:
        return (await self.fetch(url, params=params, headers=headers)).body

    async def get_text(
        self,
        url: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> str:
        return (await self.fetch(url, params=params, headers=headers)).text()

    async def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        try:
            return json.loads(await self.get_bytes(url, params=params, headers=headers))
        except ValueError as exc:
            raise FetchError(f"InvalidJSON: {exc}") from exc

    async def aclose(self) -> None:
        await self._client.aclose()


_default: Fetcher | None = None


def default_fetcher() -> Fetcher:
    """Lazy process-wide fetcher used by the MCP tool wrappers."""
    global _default
    if _default is None:
        _default = Fetcher()
    return _default
