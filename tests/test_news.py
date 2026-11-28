from datetime import datetime, timezone
from email.utils import format_datetime

import httpx
import pytest

from tech_brief import sources
from tech_brief.gather.news import MAX_FEEDS_PER_CALL, get_tech_news
from tech_brief.sources import Feed

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def pub(day: int, hour: int = 9) -> str:
    return format_datetime(datetime(2026, 11, day, hour, 0, tzinfo=timezone.utc))


def rss(*items: tuple[str, str, str | None]) -> httpx.Response:
    parts = []
    for title, url, date in items:
        stamp = f"<pubDate>{date}</pubDate>" if date else ""
        parts.append(f"<item><title>{title}</title><link>{url}</link>{stamp}</item>")
    body = "<rss version='2.0'><channel>" + "".join(parts) + "</channel></rss>"
    return httpx.Response(200, content=body.encode())


def feed(name: str, cat: str, sub: str, **kw) -> Feed:
    return Feed(name, f"https://{name.lower().replace(' ', '-')}.test/feed", cat, sub, **kw)


@pytest.fixture
def registry(monkeypatch):
    feeds = (
        feed("A1", "cat-a", "sub-1"),
        feed("A2", "cat-a", "sub-1"),
        feed("B1", "cat-a", "sub-2", official=True, authority="official"),
        feed("C1", "cat-b", "sub-3", discovery_only=True),
    )
    monkeypatch.setattr(sources, "FEEDS", feeds)
    monkeypatch.setattr(sources, "TAXONOMY", {"cat-a": ("sub-1", "sub-2"), "cat-b": ("sub-3",)})
    return feeds


async def test_requires_category_or_subcategory(registry, make_fetcher):
    with pytest.raises(ValueError, match="category or subcategory"):
        await get_tech_news(make_fetcher({}), now=NOW)


async def test_unknown_names_list_valid_ones(registry, make_fetcher):
    with pytest.raises(ValueError, match="cat-a.*cat-b"):
        await get_tech_news(make_fetcher({}), category="nope", now=NOW)
    with pytest.raises(ValueError, match="sub-1.*sub-2.*sub-3"):
        await get_tech_news(make_fetcher({}), subcategory="nope", now=NOW)


async def test_subcategory_must_belong_to_category(registry, make_fetcher):
    with pytest.raises(ValueError, match="not in category"):
        await get_tech_news(make_fetcher({}), category="cat-a", subcategory="sub-3", now=NOW)


@pytest.mark.parametrize("kw", [{"hours": 0}, {"hours": -1}, {"limit": 0}, {"per_feed": 0}])
async def test_hours_limit_per_feed_must_be_positive(registry, make_fetcher, kw):
    with pytest.raises(ValueError, match="positive"):
        await get_tech_news(make_fetcher({}), category="cat-a", now=NOW, **kw)


async def test_only_requested_subcategory_is_fetched(registry, make_fetcher):
    fetcher = make_fetcher(
        {
            "https://a1.test/feed": rss(("a1", "https://x.test/1", pub(25))),
            "https://a2.test/feed": rss(("a2", "https://x.test/2", pub(25))),
        }
    )
    result = await get_tech_news(fetcher, subcategory="sub-1", now=NOW)
    assert sorted(str(r.url) for r in fetcher.requests) == [
        "https://a1.test/feed",
        "https://a2.test/feed",
    ]
    assert {i["title"] for i in result["items"]} == {"a1", "a2"}
    assert result["truncated"] is False and result["skipped_subcategories"] == []


async def test_items_carry_routing_extra(registry, make_fetcher):
    fetcher = make_fetcher({"https://c1.test/feed": rss(("c", "https://x.test/c", pub(25)))})
    result = await get_tech_news(fetcher, category="cat-b", now=NOW)
    item = result["items"][0]
    assert item["extra"] == {
        "category": "cat-b",
        "subcategory": "sub-3",
        "authority": "media",
        "discovery_only": True,
    }
    assert item["official"] is False


async def test_category_over_cap_truncates_whole_subcategories(monkeypatch, make_fetcher):
    big = tuple(feed(f"X{i}", "cat-big", "sub-x") for i in range(10)) + tuple(
        feed(f"Y{i}", "cat-big", "sub-y") for i in range(8)
    )
    monkeypatch.setattr(sources, "FEEDS", big)
    monkeypatch.setattr(sources, "TAXONOMY", {"cat-big": ("sub-x", "sub-y")})
    routes = {f.url: rss((f.name, f"https://x.test/{f.name}", pub(25))) for f in big}
    fetcher = make_fetcher(routes)
    result = await get_tech_news(fetcher, category="cat-big", now=NOW, limit=100)
    assert result["truncated"] is True
    assert result["skipped_subcategories"] == ["sub-y"]
    assert len(fetcher.requests) == 10 <= MAX_FEEDS_PER_CALL
    assert all(i["extra"]["subcategory"] == "sub-x" for i in result["items"])


async def test_blocked_and_malformed_feeds_become_errors_others_returned(registry, make_fetcher):
    fetcher = make_fetcher(
        {
            "https://a1.test/feed": httpx.Response(429, content=b"slow down"),
            "https://a2.test/feed": httpx.Response(200, content=b"<html>blocked</html>"),
            "https://b1.test/feed": rss(("ok", "https://x.test/ok", pub(25))),
        }
    )
    result = await get_tech_news(fetcher, category="cat-a", now=NOW)
    assert [i["title"] for i in result["items"]] == ["ok"]
    errors = {e["source"]: e["error"] for e in result["errors"]}
    assert errors["A1"].startswith("429")
    assert "not a feed" in errors["A2"]


async def test_undated_items_kept_with_unknown_precision(registry, make_fetcher):
    fetcher = make_fetcher({"https://c1.test/feed": rss(("u", "https://x.test/u", None))})
    result = await get_tech_news(fetcher, category="cat-b", now=NOW)
    assert result["items"][0]["published_at"] is None
    assert result["items"][0]["date_precision"] == "unknown"


async def test_per_feed_and_total_limits_newest_first(registry, make_fetcher):
    a1 = rss(*((f"a1-{d}", f"https://x.test/a1-{d}", pub(d)) for d in range(18, 26)))
    a2 = rss(*((f"a2-{d}", f"https://x.test/a2-{d}", pub(d, 10)) for d in range(18, 26)))
    fetcher = make_fetcher({"https://a1.test/feed": a1, "https://a2.test/feed": a2})
    result = await get_tech_news(fetcher, subcategory="sub-1", per_feed=3, limit=4, now=NOW)
    assert [i["title"] for i in result["items"]] == ["a2-25", "a1-25", "a2-24", "a1-24"]


async def test_items_older_than_hours_dropped(registry, make_fetcher):
    fetcher = make_fetcher(
        {
            "https://c1.test/feed": rss(
                ("fresh", "https://x.test/f", pub(26, 6)),
                ("stale", "https://x.test/s", pub(20)),
            )
        }
    )
    result = await get_tech_news(fetcher, category="cat-b", hours=24, now=NOW)
    assert [i["title"] for i in result["items"]] == ["fresh"]


async def test_undated_items_are_not_cut_off_by_the_total_limit(monkeypatch, make_fetcher):
    feeds = (
        feed("D1", "cat-a", "sub-1"),
        feed("D2", "cat-a", "sub-1"),
        feed("U1", "cat-a", "sub-1"),
    )
    monkeypatch.setattr(sources, "FEEDS", feeds)
    monkeypatch.setattr(sources, "TAXONOMY", {"cat-a": ("sub-1",)})

    def dated(tag: str, hour: int) -> httpx.Response:
        return rss(
            *((f"{tag}-{d}", f"https://x.test/{tag}-{d}", pub(d, hour)) for d in range(18, 26))
        )

    fetcher = make_fetcher(
        {
            "https://d1.test/feed": dated("d1", 9),
            "https://d2.test/feed": dated("d2", 10),
            "https://u1.test/feed": rss(
                ("undated-a", "https://x.test/ua", None), ("undated-b", "https://x.test/ub", None)
            ),
        }
    )
    result = await get_tech_news(fetcher, subcategory="sub-1", per_feed=8, limit=5, now=NOW)
    titles = [i["title"] for i in result["items"]]
    assert len([t for t in titles if t.startswith("d")]) == 5  # limit caps dated items
    assert {"undated-a", "undated-b"} <= set(titles)  # undated are never silently dropped


@pytest.mark.parametrize("hours", [10**8, 24 * 365 * 5 + 1])
async def test_absurd_hours_is_a_value_error_not_an_overflow(registry, make_fetcher, hours):
    with pytest.raises(ValueError, match="at most"):
        await get_tech_news(make_fetcher({}), category="cat-a", hours=hours, now=NOW)


async def test_category_all_fetches_every_feed_without_cap(monkeypatch, make_fetcher):
    big = tuple(feed(f"X{i}", "cat-a", "sub-x") for i in range(10)) + tuple(
        feed(f"Y{i}", "cat-b", "sub-y") for i in range(8)
    )
    monkeypatch.setattr(sources, "FEEDS", big)
    monkeypatch.setattr(sources, "TAXONOMY", {"cat-a": ("sub-x",), "cat-b": ("sub-y",)})
    routes = {f.url: rss((f.name, f"https://x.test/{f.name}", pub(25))) for f in big}
    fetcher = make_fetcher(routes)
    result = await get_tech_news(fetcher, category="all", now=NOW, limit=100)
    assert result["truncated"] is False and result["skipped_subcategories"] == []
    assert len(fetcher.requests) == 18 > MAX_FEEDS_PER_CALL


async def test_category_all_rejects_subcategory(registry, make_fetcher):
    with pytest.raises(ValueError, match="cannot be combined"):
        await get_tech_news(make_fetcher({}), category="all", subcategory="sub-x", now=NOW)
