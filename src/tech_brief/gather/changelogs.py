"""Vendor model changelog pages (filled in by the changelog-parser task)."""

from tech_brief.http import Fetcher
from tech_brief.models import Item, SourceError


async def fetch_changelog_releases(
    fetcher: Fetcher, hours: int
) -> tuple[list[Item], list[SourceError]]:
    return [], []
