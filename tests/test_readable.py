import httpx
import pytest

from tech_brief import readable
from tech_brief.readable import extract_text, fetch_readable

ARTICLE = """<html><body><nav>menu</nav><article><h1>Big news today</h1>
<p>First paragraph of the article, long enough to be considered readable text.</p>
<p>Second paragraph with more detail about what happened and why it matters.</p>
</article></body></html>"""


def test_extract_text_uses_trafilatura_for_real_articles():
    text = extract_text(ARTICLE)
    assert text is not None
    assert "First paragraph" in text and "menu" not in text


def test_extract_text_falls_back_to_article_text_when_trafilatura_finds_nothing(monkeypatch):
    monkeypatch.setattr(readable.trafilatura, "extract", lambda *a, **k: None)
    page = "<html><body><nav>skip</nav><article><p>Hello world</p></article></body></html>"
    assert extract_text(page) == "Hello world"


def test_extract_text_returns_none_when_nothing_is_readable(monkeypatch):
    monkeypatch.setattr(readable.trafilatura, "extract", lambda *a, **k: None)
    assert extract_text("<html><body></body></html>") is None
    assert extract_text("") is None


def html_response(body: str, ctype: str = "text/html") -> httpx.Response:
    return httpx.Response(200, headers={"content-type": ctype}, content=body.encode())


URL = "https://example.com/post"


async def test_fetch_readable_success_and_truncation(make_fetcher):
    long_page = "<html><body><article>" + "<p>word " * 400 + "</article></body></html>"
    fetcher = make_fetcher({URL: html_response(long_page)})
    result = await fetch_readable(fetcher, URL, 500)
    assert len(result["content"]) == 500
    assert result["content_truncated"] is True
    short = await fetch_readable(make_fetcher({URL: html_response(ARTICLE)}), URL, 8000)
    assert short["content_truncated"] is False


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx.Response(403, content=b"no"), "403"),
        (
            httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"),
            "not an HTML page (application/pdf)",
        ),
        (
            html_response('<html><body><div id="root"></div><script>x()</script></body></html>'),
            "could not extract readable text (page may need JavaScript)",
        ),
    ],
)
async def test_fetch_readable_never_raises(make_fetcher, response, expected):
    result = await fetch_readable(make_fetcher({URL: response}), URL, 8000)
    assert set(result) == {"content_error"}
    assert expected in result["content_error"]


async def test_fetch_readable_unsupported_scheme_and_timeout(make_fetcher):
    assert await fetch_readable(make_fetcher({}), "ftp://example.com/x", 100) == {
        "content_error": "unsupported URL scheme"
    }

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    result = await fetch_readable(make_fetcher({URL: handler}), URL, 100)
    assert result["content_error"].startswith("ReadTimeout")


async def test_fetch_readable_accepts_pages_larger_than_the_feed_cap(make_fetcher):
    body = "<html><body><article>" + "<p>" + "word " * 600_000 + "</p></article></body></html>"
    assert len(body) > 2_000_000
    fetcher = make_fetcher({URL: html_response(body)})
    result = await fetch_readable(fetcher, URL, 500)
    assert result["content_truncated"] is True and len(result["content"]) == 500
