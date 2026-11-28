from collections import Counter

from tech_brief import sources
from tech_brief.gather.news import list_categories
from tech_brief.sources import FEEDS, TAXONOMY, feeds_for

EXCLUDED = (
    "the verge",
    "cnet",
    "gizmodo",
    "engadget",
    "readwrite",
    "wired",
    "mit technology review",
    "product hunt",
    "the information",
    "404 media",
    "new scientist",
)


def test_every_feed_has_known_category_and_matching_subcategory():
    for feed in FEEDS:
        assert feed.category in TAXONOMY, feed.name
        assert feed.subcategory in TAXONOMY[feed.category], feed.name


def test_every_taxonomy_subcategory_has_feeds():
    used = {(f.category, f.subcategory) for f in FEEDS}
    for category, subs in TAXONOMY.items():
        for sub in subs:
            assert (category, sub) in used, f"{category}/{sub} has no feeds"


def test_feed_urls_are_unique_https():
    urls = [f.url for f in FEEDS]
    assert all(u.startswith("https://") for u in urls), [u for u in urls if "https://" not in u]
    assert len(urls) == len(set(urls))


def test_feed_names_are_unique():
    names = [f.name for f in FEEDS]
    assert len(names) == len(set(names))


def test_subcategory_names_are_unique_across_categories():
    subs = [s for subs in TAXONOMY.values() for s in subs]
    assert len(subs) == len(set(subs))


def test_company_engineering_and_cloud_infra_exceed_15_feeds():
    counts = Counter(f.category for f in FEEDS)
    assert counts["company-engineering"] > 15
    assert counts["cloud-infra"] > 15


def test_excluded_sources_are_absent():
    for feed in FEEDS:
        for banned in EXCLUDED:
            assert banned not in feed.name.lower(), f"{feed.name} violates the vetting rule"


def test_first_party_blogs_are_official_and_funding_feeds_discovery_only():
    by_name = {f.name: f for f in FEEDS}
    assert by_name["GitHub Blog"].official and by_name["GitHub Blog"].authority == "official"
    assert by_name["TechCrunch"].authority == "media" and not by_name["TechCrunch"].official
    assert by_name["Crunchbase News"].discovery_only
    assert by_name["Lobsters"].authority == "community"


def test_feeds_for_subcategory_and_category():
    assert {f.subcategory for f in feeds_for(None, "funding")} == {"funding"}
    cat = feeds_for("security", None)
    assert {f.category for f in cat} == {"security"}
    # category results follow the taxonomy's subcategory order
    order = [f.subcategory for f in cat]
    assert order == sorted(order, key=TAXONOMY["security"].index)


def test_list_categories_counts_match_feeds():
    listing = list_categories()
    assert list(listing) == list(TAXONOMY)
    assert sum(n for subs in listing.values() for n in subs.values()) == len(FEEDS)
    assert listing["tech-news"]["funding"] == 2


def test_registry_has_42_orgs_and_the_anthropic_sitemap():
    assert len(sources.MODEL_ORGS) == 42
    assert ("OpenAI", "openai") in sources.MODEL_ORGS
    assert any(s.name == "Anthropic" and "/news/" in s.include for s in sources.SITEMAPS)
