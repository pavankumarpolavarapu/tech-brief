from datetime import datetime, timezone

import pytest

from tech_brief.models import (
    RAW_SUMMARY_MAX,
    make_item,
    make_result,
    normalize_url,
    parse_datetime,
    within_hours,
)

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def _item(url: str, published: str | None, title: str = "t"):
    return make_item(title=title, url=url, source="s", published=published)


def test_parse_datetime_rfc822_is_time_precision():
    assert parse_datetime("Wed, 25 Nov 2026 09:00:00 +0000") == (
        "2026-11-25T09:00:00Z",
        "time",
    )


def test_parse_datetime_iso_with_offset_is_converted_to_utc():
    assert parse_datetime("2026-11-25T14:30:00+05:30") == ("2026-11-25T09:00:00Z", "time")


def test_parse_datetime_date_only_is_day_precision():
    assert parse_datetime("2026-11-25") == ("2026-11-25", "day")


def test_parse_datetime_garbage_is_unknown():
    assert parse_datetime("n/a") == (None, "unknown")
    assert parse_datetime(None) == (None, "unknown")
    assert parse_datetime("") == (None, "unknown")


def test_normalize_url_drops_tracking_and_fragment():
    assert normalize_url("https://A.com/x/?utm_source=t&id=2#top") == "https://a.com/x?id=2"
    assert normalize_url("HTTPS://a.com/") == "https://a.com"
    assert normalize_url("https://a.com/p?ref=rss") == "https://a.com/p"


def test_make_result_dedups_by_normalized_url():
    a = _item("https://a.com/x?utm_medium=rss", "2026-11-25", "first")
    b = _item("https://A.com/x/", "2026-11-26", "second")
    result = make_result([a, b], [])
    assert [i["title"] for i in result["items"]] == ["first"]


def test_make_result_orders_newest_first_undated_last():
    old = _item("https://a.com/1", "Mon, 23 Nov 2026 09:00:00 +0000")
    undated = _item("https://a.com/2", None)
    new = _item("https://a.com/3", "2026-11-25")
    result = make_result([old, undated, new], [{"source": "x", "error": "boom"}])
    assert [i["url"] for i in result["items"]] == [
        "https://a.com/3",
        "https://a.com/1",
        "https://a.com/2",
    ]
    assert result["errors"] == [{"source": "x", "error": "boom"}]
    assert result["fetched_at"].endswith("Z")


def test_make_item_strips_html_and_truncates_to_500():
    item = make_item(
        title="t",
        url="https://a.com",
        source="s",
        raw_summary="<p>Hello &amp; <b>world</b></p>" + "x" * 1000,
    )
    assert item["raw_summary"].startswith("Hello & world")
    assert "<" not in item["raw_summary"]
    assert len(item["raw_summary"]) == RAW_SUMMARY_MAX == 500


def test_make_item_defaults():
    item = _item("https://a.com", None)
    assert item["official"] is False
    assert item["extra"] == {}
    assert item["published_at"] is None
    assert item["date_precision"] == "unknown"


def test_within_hours_keeps_undated_and_boundary_day():
    assert within_hours(_item("https://a.com/u", None), 24, NOW)
    assert within_hours(_item("https://a.com/d1", "2026-11-25"), 24, NOW)
    assert not within_hours(_item("https://a.com/d2", "2026-11-24"), 24, NOW)
    assert within_hours(_item("https://a.com/t1", "2026-11-26T00:00:00Z"), 24, NOW)
    assert not within_hours(_item("https://a.com/t2", "2026-11-25T11:59:00Z"), 24, NOW)


def test_make_result_keeps_items_on_one_page_with_different_titles_when_urls_have_anchors():
    a = make_item(
        title="qwen4-max", url="https://d.test/log#nov-20", source="s", published="2026-11-20"
    )
    b = make_item(
        title="qwen-audio", url="https://d.test/log#nov-20", source="s", published="2026-11-20"
    )
    c = make_item(
        title="qwen4-max", url="https://d.test/log#nov-20", source="s", published="2026-11-20"
    )
    result = make_result([a, b, c], [])
    assert sorted(i["title"] for i in result["items"]) == ["qwen-audio", "qwen4-max"]


def test_parse_datetime_non_string_is_unknown():
    assert parse_datetime(123) == (None, "unknown")  # type: ignore[arg-type]
    assert parse_datetime(["x"]) == (None, "unknown")  # type: ignore[arg-type]


def test_require_hours_bounds():
    from tech_brief.models import MAX_HOURS, require_hours

    require_hours(1)
    require_hours(MAX_HOURS)
    with pytest.raises(ValueError, match="positive"):
        require_hours(0)
    with pytest.raises(ValueError, match="at most"):
        require_hours(MAX_HOURS + 1)
