"""Category-routed news gathering."""

from collections import Counter

from tech_brief.sources import FEEDS, TAXONOMY


def list_categories() -> dict[str, dict[str, int]]:
    """The taxonomy with feed counts per subcategory. No network calls."""
    counts = Counter((f.category, f.subcategory) for f in FEEDS)
    return {
        category: {sub: counts[(category, sub)] for sub in subs}
        for category, subs in TAXONOMY.items()
    }
