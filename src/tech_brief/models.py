"""Result shapes and small helpers shared by every gathering tool."""

import contextlib
import html
import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Literal, TypedDict
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DatePrecision = Literal["time", "day", "unknown"]

RAW_SUMMARY_MAX = 500
MAX_HOURS = 24 * 365 * 5  # five years; larger windows overflow date math and mean nothing

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXTRA_FORMATS = ("%b %d, %Y %H:%M:%S%z", "%a, %d %b %Y %H:%M:%S %Z")


class Item(TypedDict):
    title: str
    url: str
    published_at: str | None
    date_precision: DatePrecision
    source: str
    official: bool
    raw_summary: str
    extra: dict[str, Any]


class SourceError(TypedDict):
    source: str
    error: str


class Result(TypedDict):
    items: list[Item]
    errors: list[SourceError]
    fetched_at: str


def require_hours(hours: int) -> None:
    """Shared validation for every `hours` window argument."""
    if hours <= 0:
        raise ValueError(f"hours must be a positive integer, got {hours}")
    if hours > MAX_HOURS:
        raise ValueError(f"hours must be at most {MAX_HOURS} (five years), got {hours}")


def normalize_url(url: str, *, keep_fragment: bool = False) -> str:
    """Canonical form for exact-URL dedup: lowercase host, no tracking or trailing /.

    The fragment is dropped unless `keep_fragment` is set.
    """
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.startswith("utm_") and k != "ref"
    ]
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            urlencode(query),
            parts.fragment if keep_fragment else "",
        )
    )


def _parse_aware(value: str) -> datetime | None:
    text = value.strip()
    candidates: list[datetime] = []
    with contextlib.suppress(ValueError):
        candidates.append(datetime.fromisoformat(text.replace("Z", "+00:00")))
    with contextlib.suppress(TypeError, ValueError, IndexError):
        candidates.append(parsedate_to_datetime(text))
    for fmt in _EXTRA_FORMATS:
        try:
            candidates.append(datetime.strptime(text, fmt))
        except ValueError:
            continue
    if not candidates:
        return None
    parsed = candidates[0]
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_datetime(value: str | None) -> tuple[str | None, DatePrecision]:
    """Return (UTC ISO string, precision). Date-only inputs stay date-only: no invented time."""
    if not isinstance(value, str) or not value.strip():
        return None, "unknown"
    text = value.strip()
    if _DATE_ONLY.match(text):
        try:
            date.fromisoformat(text)
        except ValueError:
            return None, "unknown"
        return text, "day"
    parsed = _parse_aware(text)
    if parsed is None:
        return None, "unknown"
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ"), "time"


def _as_datetime(item: Item) -> datetime | None:
    published = item["published_at"]
    if not published:
        return None
    if item["date_precision"] == "day":
        return datetime.fromisoformat(published).replace(tzinfo=timezone.utc)
    return datetime.strptime(published, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _clean_text(raw: str) -> str:
    text = html.unescape(_TAG.sub(" ", raw))
    text = _SPACE.sub(" ", text).strip()
    if len(text) > RAW_SUMMARY_MAX:
        text = text[: RAW_SUMMARY_MAX - 1] + "…"
    return text


def make_item(
    *,
    title: str,
    url: str,
    source: str,
    published: str | None = None,
    official: bool = False,
    raw_summary: str = "",
    extra: Mapping[str, Any] | None = None,
) -> Item:
    published_at, precision = parse_datetime(published)
    return Item(
        title=_SPACE.sub(" ", html.unescape(title)).strip(),
        url=url.strip(),
        published_at=published_at,
        date_precision=precision,
        source=source,
        official=official,
        raw_summary=_clean_text(raw_summary),
        extra=dict(extra or {}),
    )


def within_hours(item: Item, hours: int, now: datetime) -> bool:
    """Undated items are kept (precision "unknown" tells the caller); day precision is by date."""
    stamp = _as_datetime(item)
    if stamp is None:
        return True
    cutoff = now - timedelta(hours=hours)
    if item["date_precision"] == "day":
        return stamp.date() >= cutoff.date()
    return stamp >= cutoff


def _dedup_key(item: Item) -> str:
    """Exact-URL key. URLs with an anchor (changelog sections) also key on the title, because
    several distinct entries can live on one page."""
    url = item["url"]
    if "#" in url:
        return f"{normalize_url(url, keep_fragment=True)}|{item['title']}"
    return normalize_url(url)


def make_result(items: list[Item], errors: list[SourceError]) -> Result:
    """Dedup by normalized URL (first wins), newest first, undated last."""
    seen: set[str] = set()
    unique: list[Item] = []
    for item in items:
        key = _dedup_key(item)
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)

    def sort_key(item: Item) -> tuple[bool, float]:
        stamp = _as_datetime(item)
        return (stamp is None, -stamp.timestamp() if stamp else 0.0)

    unique.sort(key=sort_key)
    return Result(
        items=unique,
        errors=list(errors),
        fetched_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
