import time
from pathlib import Path

import pytest

from tech_brief.feeds import parse_feed

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_parses_rss2_items():
    items = parse_feed(load("rss2.xml"), source="Example", official=True)
    assert [i["title"] for i in items] == ["First & foremost", "Second"]  # no-link item skipped
    first = items[0]
    assert first["url"] == "https://example.com/first"
    assert first["published_at"] == "2026-11-25T09:00:00Z"
    assert first["date_precision"] == "time"
    assert first["source"] == "Example"
    assert first["official"] is True
    assert first["raw_summary"] == "Full body text"  # content:encoded wins, HTML stripped
    assert items[1]["raw_summary"] == "Plain description"
    assert items[1]["published_at"] == "2026-11-24T18:30:00Z"


def test_parses_atom_link_rel_alternate_and_published():
    items = parse_feed(load("atom.xml"), source="Atom")
    assert items[0]["url"] == "https://example.com/atom-entry"  # not rel=replies
    assert items[0]["published_at"] == "2026-11-25T09:00:00Z"  # published beats updated
    assert items[0]["raw_summary"] == "Short summary"
    assert items[1]["url"] == "https://example.com/updated-only"
    assert items[1]["published_at"] == "2026-11-24T10:00:00Z"  # falls back to updated


def test_parses_rdf_dc_date():
    items = parse_feed(load("rdf.xml"), source="RDF")
    assert len(items) == 1
    assert items[0]["url"] == "https://example.com/rdf-1"
    assert items[0]["published_at"] == "2026-11-25T12:08:12Z"
    assert items[0]["raw_summary"] == "RDF description"


def test_undated_items_have_unknown_precision():
    items = parse_feed(load("undated.xml"), source="NoDates")
    assert len(items) == 2
    for item in items:
        assert item["published_at"] is None
        assert item["date_precision"] == "unknown"


def test_html_page_raises_value_error():
    with pytest.raises(ValueError, match="not a feed"):
        parse_feed(b"<!doctype html><html><body>Access denied</body></html>", source="X")
    with pytest.raises(ValueError, match="not a feed"):
        parse_feed(b"", source="X")


def test_truncated_xml_returns_items_parsed_so_far():
    body = (
        b"<rss><channel><item><title>A</title><link>https://a.com/1</link></item>"
        b"<item><title>B</title><li"
    )
    items = parse_feed(body, source="Cut")
    assert [i["title"] for i in items] == ["A"]


def test_entities_are_not_expanded():
    started = time.monotonic()
    items = parse_feed(load("hostile_entities.xml"), source="Hostile")
    assert time.monotonic() - started < 1.0
    assert len(items) == 1
    assert len(items[0]["title"]) < 100
    assert len(items[0]["raw_summary"]) < 100


def test_extra_is_copied_onto_every_item_independently():
    items = parse_feed(load("rss2.xml"), source="E", extra={"category": "ai-ml"})
    assert all(i["extra"] == {"category": "ai-ml"} for i in items)
    items[0]["extra"]["mutated"] = True
    assert "mutated" not in items[1]["extra"]
