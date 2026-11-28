"""RSS 2.0, Atom and RDF/RSS 1.0 parsing into the shared Item shape."""

from collections.abc import Mapping
from typing import Any

from lxml import etree

from tech_brief.models import Item, make_item

_ROOTS = {"rss", "feed", "RDF"}
# Preference order for each field, by local tag name (namespaces are ignored).
_SUMMARY_TAGS = ("encoded", "description", "summary", "content")
_DATE_TAGS = ("pubDate", "published", "updated", "date")


def _local(tag: Any) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _text(element: Any) -> str:
    return "".join(element.itertext()).strip()


def _link(entry: Any) -> str:
    href = ""
    for child in entry:
        if _local(child.tag) != "link":
            continue
        text = _text(child)
        if text:
            return text
        if not href and child.get("href") and child.get("rel") in (None, "alternate"):
            href = child.get("href")
    return href


def _first(entry: Any, names: tuple[str, ...]) -> str:
    by_name: dict[str, str] = {}
    for child in entry:
        name = _local(child.tag)
        if name in names and name not in by_name:
            by_name[name] = _text(child)
    return next((by_name[n] for n in names if by_name.get(n)), "")


def parse_feed(
    body: bytes,
    *,
    source: str,
    official: bool = False,
    extra: Mapping[str, Any] | None = None,
) -> list[Item]:
    """Parse a feed body. Raises ValueError("not a feed") for HTML or empty/garbage bodies.

    Entities are never expanded and nothing is fetched; broken XML yields what was parsed.
    """
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        recover=True,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )
    try:
        root = etree.fromstring(body, parser)
    except etree.XMLSyntaxError as exc:
        raise ValueError("not a feed") from exc
    if root is None or _local(root.tag) not in _ROOTS:
        raise ValueError("not a feed")

    items: list[Item] = []
    for entry in root.iter():
        if _local(entry.tag) not in {"item", "entry"}:
            continue
        url = _link(entry)
        if not url:
            continue
        items.append(
            make_item(
                title=_first(entry, ("title",)) or url,
                url=url,
                source=source,
                published=_first(entry, _DATE_TAGS) or None,
                official=official,
                raw_summary=_first(entry, _SUMMARY_TAGS),
                extra=extra,
            )
        )
    return items
