"""Characterization of get_article: its output must not change when extraction is shared."""

import json
import os
from pathlib import Path

import httpx
import pytest

from tech_brief import server

GOLDEN = Path(__file__).parent / "fixtures" / "get_article_golden.json"
HN = "https://hacker-news.firebaseio.com/v0/item/{}.json"
POST = "https://example.com/post"

PAGE = """<html><head><title>T</title></head><body>
<nav>menu menu</nav>
<article><h1>Big news today</h1>
<p>First paragraph of the article, long enough to be considered readable text by the extractor.</p>
<p>Second paragraph with more detail about the thing that happened and why it matters.</p>
<ul><li>First point</li><li>Second point</li></ul>
</article><footer>footer links</footer></body></html>"""


def table() -> dict[str, httpx.Response]:
    story = {
        "id": 42,
        "title": "Show HN: Foo",
        "url": POST,
        "by": "alice",
        "score": 123,
        "descendants": 3,
        "time": 1764151200,
        "text": "<p>Hi<p>there &amp; welcome",
        "kids": [101, 102, 103],
    }
    return {
        HN.format(42): httpx.Response(200, json=story),
        HN.format(101): httpx.Response(
            200, json={"id": 101, "by": "bob", "text": "Great <i>post</i> &amp; thanks"}
        ),
        HN.format(102): httpx.Response(200, json={"id": 102, "dead": True, "text": "spam"}),
        HN.format(103): httpx.Response(200, json={"id": 103, "by": "carol", "text": "one<p>two"}),
        POST: httpx.Response(200, headers={"content-type": "text/html"}, content=PAGE.encode()),
    }


@pytest.fixture
def mocked_world(monkeypatch, make_fetcher):
    routes = table()
    fetcher = make_fetcher(routes)  # built before httpx.AsyncClient is patched
    real = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        r = routes[str(request.url).split("?")[0]]
        return httpx.Response(r.status_code, headers=r.headers, content=r.content)

    def factory(**kwargs):
        kwargs.pop("follow_redirects", None)
        return real(transport=httpx.MockTransport(handler), follow_redirects=True, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    monkeypatch.setattr(server, "default_fetcher", lambda: fetcher)


async def test_get_article_output_unchanged(mocked_world):
    result = await server.get_article("42", max_comments=10)
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    assert result == json.loads(GOLDEN.read_text())
    # spot checks so the golden file cannot silently be empty or wrong
    assert [c["author"] for c in result["top_comments"]] == ["bob", "carol"]
    assert "First paragraph" in result["content"]
    assert result["content_truncated"] is False
    assert result["hn_url"] == "https://news.ycombinator.com/item?id=42"


async def test_get_article_without_content_skips_the_page(mocked_world):
    result = await server.get_article("42", include_content=False)
    assert "content" not in result and "content_error" not in result
