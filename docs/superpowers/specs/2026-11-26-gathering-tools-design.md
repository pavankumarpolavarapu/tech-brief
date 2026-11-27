# tech-brief: tech update gathering tools

Status: draft for approval, 2026-11-26

## Intent and why

The `daily-briefing` skill in `Rion-Wu-tech/ai-daily-briefing` gathers AI updates through a
6,100-line synchronous Python class (`briefing.py`) run from a shell script. That ties gathering
to one repo, one CLI and one client. `tech-brief` is already an MCP server (stdio, async `httpx`,
`mypy --strict`) but only exposes Hacker News tools.

Port the **gathering** part of that skill into `tech-brief` as MCP tools so any MCP client can
collect fresh, source-linked **tech** updates. The skill is AI-focused, but the server is
generalized to tech: AI is one category among several, and every source belongs to one category and one subcategory. The model does the editorial work (selection, writing,
classification, drafting) on top of what the tools return.

## Goals

- Tools that fetch and normalize updates from the skill's no-auth sources.
- One shared item shape across tools, so the client treats results uniformly.
- A failing source never fails a tool: it is named in the result and the rest is returned.
- Stateless: no database, no history, no feedback storage.
- Passes the repo's existing checks (`ruff`, `mypy --strict`, pre-commit).

## Non-goals

- Scoring, ranking, section sorting, industry-layer or event-type classification.
- Category or keyword filtering of items. STEM scope is enforced by vetting sources only.
- Cross-source dedup or merging, corroboration counts and confidence labels. The same story
  from several sources is returned as separate items; the model judges agreement itself.
  (Exact-URL dedup inside a single tool call stays.)
- Summary hints of any kind (the Chinese hints are explicitly dropped), X drafts, Markdown or
  HTML output, validation. These stay in the skill.
- X (Twitter) account search and industry web-search groups: they need a paid Bearer token.
  Not ported, no placeholder tool.
- `aihot` (aggregator, discovery-only, fragile to scrape).
- Feedback and weekly review (SQLite-backed).
- Changing or removing `briefing.py`. `python briefing.py --dry-run --no-save` must keep working.

## Anti-goals

- Importing or shelling out to `briefing.py`, or adding `requests`, `bs4` or `yaml` to
  `tech-brief`.
- Tools that return one huge merged packet, or that hide a failed source.
- Presenting a popularity signal (HF trending, GitHub trending) as an official release.

## Constraints

- Python in `tech-brief` stays async `httpx`; reuse `lxml` and `trafilatura` already in
  `pyproject.toml`.
- Strict typing, line length 100, tools registered with `@mcp.tool()` on the existing `mcp`.
- Never write to stdout (it carries the MCP protocol).
- Public sources only, with a timeout per request and bounded concurrency.

## Approaches considered

- **A. One tool per source family (chosen).** Small typed responses, easy to test, the model
  decides what to call per briefing (replaces `--mode`/`--focus`). Costs more tool calls.
- **B. One `gather_updates` tool returning a merged packet.** Fewer calls, but rebuilds the
  scoring and section logic (editorial work), with large responses and one slow source
  stalling the call.
- **C. Wrap `briefing.py --editorial-packet`.** Quickest, but couples repos, drags sync
  dependencies and Chinese hints into a strict-typed server, and writes SQLite from a
  stateless one.

## Design

### Common result shape

Every new tool returns:

```json
{
  "items": [
    {
      "title": "...", "url": "...", "published_at": "2026-11-25T09:00:00Z",
      "date_precision": "time | day | unknown",
      "source": "OpenAI", "official": true, "raw_summary": "...",
      "extra": {}
    }
  ],
  "errors": [{"source": "Mistral changelog", "error": "TimeoutException: ..."}],
  "fetched_at": "..."
}
```

`raw_summary` is the source's own text (feed description, release body), truncated, never
generated. `date_precision` makes date-only sources honest instead of inventing a time.
`official` is true only for first-party sources. `extra` carries per-tool fields (for example
`release_kind`, `model_id`, `likes`, `stars_today`, `authority`, `discovery_only`).
Items are deduplicated by normalized URL within a tool call.

### Tools

| Tool | Sources (from `config.yaml`) | Params |
|------|------------------------------|--------|
| `get_model_releases` | `ai_official` feeds, `official_model_orgs` (Hugging Face by author), `model_changelogs` (Mistral, Qwen parsers), `official_sitemaps` (Anthropic) | `hours=336` |
| `get_github_releases` | `github_releases` repos (stable releases only); defaults to the current AI tool repos, any `owner/repo` accepted | `repos`, `hours` |
| `list_categories` | the taxonomy below, with feed counts per subcategory; no network calls | none |
| `get_tech_news` | RSS feeds in the requested category or subcategory only (see Categories). Each item carries `category`, `subcategory`, `authority`, `discovery_only` | `category` or `subcategory` (one required), `hours`, `limit` |
| `get_trending_repos` | GitHub trending | `since`, `language` |
| `get_trending_models` | Hugging Face `trendingScore`, labeled as popularity, not release | `limit` |
| `get_papers` | arXiv; defaults to cs.AI, cs.CL, cs.LG, any arXiv query accepted | `query`, `limit` |
| `list_watchlist` | `official_model_pages`, `official_product_pages`, `industry_watchlist` (pages with no stable feed) | `kind` |
| `fetch_page` | any URL from the watchlist, via the existing readable-text extractor | `url`, `max_chars` |

Hacker News tools stay as they are.

### Categories and subcategories

Every source in `sources.py` has exactly one `category` and one `subcategory`. A call names a
category (all its subcategories) or one subcategory, and **only those feeds are fetched**, so
a call never fans out across the whole list. `list_categories` tells the model what exists.

| Category | Subcategories (sources) |
|----------|-------------------------|
| `tech-news` | `general` (Ars Technica Tech, TechCrunch, Slashdot, The Next Web, VentureBeat, IEEE Spectrum), `funding` (Crunchbase News, TechCrunch Venture) |
| `software` | `dev-news` (InfoQ, The Register, The New Stack, Stack Overflow Blog, Martin Fowler), `platforms-tools` (GitHub, GitLab, JetBrains, Docker, Chromium, WebKit, Microsoft .NET/TypeScript/Visual Studio, Google Developers), `community` (Lobsters) |
| `cloud-infra` | `cloud-providers` (AWS News, Azure, Google Cloud, Cloudflare, DigitalOcean, Fastly, Vercel, Supabase, Red Hat, HashiCorp), `data-platforms` (Databricks, Snowflake, MongoDB, Elastic, Redis, Confluent), `observability` (Datadog, Grafana, Sentry), `hardware-infra` (NVIDIA Technical and Blog, AMD ROCm, Google Cloud AI, AWS ML, Data Center Dynamics) |
| `ai-ml` | `labs` (OpenAI, Google DeepMind, Hugging Face, Mistral), `research-blogs` (Google Research, Microsoft Research, IBM Research, Apple ML, Amazon Science), `ai-news` (TechCrunch AI, Last Week in AI) |
| `security` | `news` (BleepingComputer, The Hacker News, Krebs, Security Affairs, The Register Security, ZDNet Security), `research` (Schneier, Google Online Security, Cisco Talos, Unit 42, CrowdStrike) |
| `company-engineering` | `consumer-platforms` (Netflix, Spotify, Airbnb, Pinterest, Lyft, Instacart, Dropbox, Etsy, Discord, Figma, Canva), `enterprise-fintech` (Shopify, Stripe, Salesforce, Palantir, Meta Engineering, Okta, Twilio) |
| `science` | `physics-space` (NASA, NASA JPL), `general-science` (Phys.org, ScienceDaily, Science News, Nature, Ars Technica Science), `math-cs` (Quanta) |

Dedicated tools stay for AI-specific and non-feed sources (`get_model_releases`,
`get_trending_models`, `get_github_releases`, `get_trending_repos`, `get_papers`). Papers use
arXiv groups (`ai`, `math`, `physics`, `stats`); they are not in this taxonomy.

This is source routing, not item filtering. The STEM rule below still applies only to which
sources are accepted.

### Performance rules

- `get_tech_news` requires a category or subcategory. No "all" default.
- Hard cap of 15 feeds per call; if a category is larger, return the first 15 by subcategory
  order and set `truncated: true` plus the skipped subcategories, so the model can ask again.
- Bounded concurrency (8 in flight), 10 s per-request timeout, no retries on 4xx.
- In-memory cache per feed URL with a 10 minute TTL, plus `ETag`/`If-Modified-Since` where the
  feed supports it, so repeat calls in a session are cheap.
- `limit` applies per feed (default 5) and in total (default 40), newest first, and items older
  than `hours` are dropped before they are returned.

**Scope is STEM (science, technology, engineering, math), enforced only by vetting sources.**
There are no category or keyword filters. A source is accepted only if its editorial scope is
STEM, it is free to read, and a live fetch returns current items. Generic news platforms and
consumer-gadget or deals outlets are excluded outright, because their feeds mix in
entertainment, shopping and politics (checked on 2026-11-26: Black Friday deals, streaming
shows, gift guides and casino regulation appeared in The Verge, CNET, Gizmodo, ZDNet and
ReadWrite). Any future feed must pass the same three checks.

Feeds, all fetched live on 2026-11-26 (the build re-checks each URL; a dead feed is dropped,
not guessed). Sources came from the existing config plus GitHub curated lists
(`plenaryapp/awesome-rss-feeds`, `fuxiaoai/tidings-rss`).

- general tech: Ars Technica Tech `https://feeds.arstechnica.com/arstechnica/technology-lab`
  (section feed replaces the all-sections index, which mixes in cars and features), TechCrunch
  `https://techcrunch.com/feed/`, Slashdot `http://rss.slashdot.org/Slashdot/slashdotMain`, The
  Next Web `https://thenextweb.com/feed/`, VentureBeat
  `https://feeds.feedburner.com/venturebeat/SZYF` (the direct feed returned 429), IEEE Spectrum
  `https://spectrum.ieee.org/feeds/feed.rss` (a few articles are member-only).
- dev/infra: InfoQ `https://feed.infoq.com/`, The Register
  `https://www.theregister.com/headlines.atom`, The New Stack `https://thenewstack.io/feed/`,
  GitHub Blog `https://github.blog/feed/`, Cloudflare Blog `https://blog.cloudflare.com/rss/`,
  Stack Overflow Blog `https://stackoverflow.blog/feed/`, GitLab
  `https://about.gitlab.com/atom.xml`, JetBrains `https://blog.jetbrains.com/feed/`, Martin
  Fowler `https://martinfowler.com/feed.atom`, AWS News Blog
  `https://aws.amazon.com/blogs/aws/feed/`, Azure Blog
  `https://azure.microsoft.com/en-us/blog/feed/`, Google blog `https://www.blog.google/rss/`.
- security: BleepingComputer `https://www.bleepingcomputer.com/feed/`, The Hacker News
  `https://feeds.feedburner.com/TheHackersNews`, Krebs on Security
  `https://krebsonsecurity.com/feed/` (about one post a week), Schneier on Security
  `https://www.schneier.com/blog/atom.xml`, Security Affairs `https://securityaffairs.com/feed`,
  The Register Security `https://www.theregister.com/security/headlines.atom`, ZDNet Security
  `https://www.zdnet.com/topic/security/rss.xml`, Google Online Security Blog
  `http://googleonlinesecurity.blogspot.com/atom.xml`.
- community: Lobsters `https://lobste.rs/rss` (Hacker News stays on its existing tools).
- ai: TechCrunch AI `https://techcrunch.com/category/artificial-intelligence/feed/`, Google
  Research `https://research.google/blog/rss/`, Amazon Science `https://www.amazon.science/index.rss`,
  Apple Machine Learning Research `https://machinelearning.apple.com/rss.xml`, Last Week in AI
  `https://lastweekin.ai/feed`.
- science: Quanta Magazine `https://www.quantamagazine.org/feed/`, Phys.org
  `https://phys.org/rss-feed/`, NASA `https://www.nasa.gov/feed/`, NASA JPL
  `https://www.jpl.nasa.gov/feeds/news`, Ars Technica Science
  `https://feeds.arstechnica.com/arstechnica/science`, ScienceDaily
  `https://www.sciencedaily.com/rss/all.xml`, Science News `https://www.sciencenews.org/feed`,
  Nature `https://www.nature.com/nature.rss` (kept at the user's request: the feed mixes free
  news with research papers that may be gated, and carries no access field, so items are
  returned as published).

### Company engineering blogs (category `company-engineering`)

Reverses the earlier exclusion of company engineering blogs. I picked about 100 large and
influential tech companies myself (big tech, semiconductors, cloud and enterprise software,
developer platforms, fintech, consumer internet, AI labs); the list is my selection, not an
official ranking. Feeds were discovered from each blog's page and tested live on 2026-11-26.
102 companies tried; these returned current items (last 90 days):

- Platform and cloud: Microsoft Research `https://www.microsoft.com/en-us/research/feed/`,
  Microsoft .NET `https://devblogs.microsoft.com/dotnet/feed/`, TypeScript
  `https://devblogs.microsoft.com/typescript/feed/`, Visual Studio
  `https://devblogs.microsoft.com/visualstudio/feed/`, Google Cloud
  `https://cloudblog.withgoogle.com/rss/`, Google Developers
  `https://feeds.feedburner.com/GDBcode` (no dates in feed), Chromium
  `https://blog.chromium.org/feeds/posts/default`, Apple WebKit `https://webkit.org/feed/`,
  Meta Engineering `https://engineering.fb.com/feed/`, IBM Research `https://research.ibm.com/rss`,
  Red Hat `https://www.redhat.com/en/rss/blog`.
- Hardware and AI infra: NVIDIA Technical `https://developer.nvidia.com/blog/feed`, AMD ROCm
  `https://rocm.blogs.amd.com/blog/atom.xml`.
- Data and developer platforms: Databricks `https://www.databricks.com/feed`, Snowflake
  `https://www.snowflake.com/feed/`, MongoDB `https://www.mongodb.com/blog/rss`, Elastic
  `https://www.elastic.co/blog/feed`, Redis `https://redis.io/feed/`, Confluent
  `https://www.confluent.io/rss.xml`, HashiCorp `https://www.hashicorp.com/blog/feed.xml`, Docker
  `https://www.docker.com/feed/`, Grafana `https://grafana.com/blog/index.xml`, Sentry
  `https://blog.sentry.io/feed.xml`, Datadog `https://www.datadoghq.com/blog/engineering/index.xml`,
  Vercel `https://vercel.com/atom`, Supabase `https://supabase.com/rss.xml`, DigitalOcean
  `https://www.digitalocean.com/rss/blog.atom`, Fastly `https://www.fastly.com/blog_rss.xml`,
  Okta `https://developer.okta.com/feed.xml`, Twilio `https://www.twilio.com/blog/feed`.
- Consumer and product engineering: Netflix `https://netflixtechblog.com/feed`, Spotify
  `https://engineering.atspotify.com/feed/`, Airbnb `https://medium.com/feed/airbnb-engineering`,
  Pinterest `https://medium.com/feed/pinterest-engineering`, Lyft `https://eng.lyft.com/feed`,
  Instacart `https://tech.instacart.com/feed`, Dropbox `https://dropbox.tech/feed`, Etsy
  `https://codeascraft.com/feed/atom/`, Discord `https://discord.com/blog/rss.xml`, Figma
  `https://www.figma.com/blog/feed/atom.xml`, Canva `https://www.canva.dev/blog/engineering/feed.xml`,
  Shopify `https://shopify.engineering/blog.atom`, Stripe `https://stripe.dev/blog/feed`,
  Salesforce `https://engineering.salesforce.com/feed/`, Palantir `https://blog.palantir.com/feed`.
- Security research: Cisco Talos `https://blog.talosintelligence.com/rss/`, Palo Alto Unit 42
  `https://unit42.paloaltonetworks.com/feed/`, CrowdStrike
  `https://www.crowdstrike.com/en-us/blog/feed/`.
- AI lab: Mistral AI `https://mistral.ai/news/rss`.

Several of these (MongoDB, Confluent, Snowflake, Databricks, CrowdStrike, Twilio, Red Hat) mix
engineering posts with product announcements; accepted because they are first-party updates.

Not included, with reason:
- Stale (nothing in 90 days): Oracle, Adobe, Block, Intuit, PayPal, Sony, Slack, Mozilla Hacks,
  New Relic. Feeds were live, so they can be re-added if they resume posting.
- Corporate news, not engineering: Reddit, eBay, Cisco's site-wide blog, GitLab releases feed.
- Empty feed: Zillow.
- Blocked or refused automated fetches (not worked around): Uber (406), Atlassian (404 page),
  X (404), Etsy blog page (403, but its feed on another host works), SAP (403), Tesla (403),
  TSMC (404), Unity (404), Workday (404), Robinhood, Snap and LinkedIn guessed feed URLs (404),
  Booking.com (404).
- No feed advertised and no known feed URL: Anthropic, Meta AI, Intel, Qualcomm, Samsung,
  Alibaba Cloud, ByteDance, Notion, Roblox, Epic Games, EA, Arm, Broadcom, Micron, Texas
  Instruments, Applied Materials, ServiceNow, Coinbase, Zoom, Akamai.
- Already in the list above: OpenAI, Hugging Face, AWS, GitHub, Cloudflare, JetBrains, Apple ML.

Excluded:
- Generic or consumer mix: The Verge, CNET, Gizmodo, Engadget, ZDNet main feed, ReadWrite.
- Paywalled or metered: The Information, Wired, MIT Technology Review, 404 Media, WSJ (401),
  NYT, Stratechery, New Scientist (406: it refused automated fetches, and it is a metered
  subscription; do not retry with a spoofed User-Agent).
- Not feeds we can rely on: third-party relays (RSSHub, WeChat mirrors), podcasts, YouTube,
  Reddit, CISA (rarely updated), Threatpost
  (defunct), EurekAlert and ESA (404), arXiv math feed (use `get_papers`).

### Layout

```
src/tech_brief/
  server.py        # registers tools (thin)
  models.py        # Item, SourceError, Result (TypedDict or dataclass)
  sources.py       # typed constants ported from config.yaml (no YAML parsing)
  http.py          # shared client, retries/timeouts, bounded concurrency, source-error capture
  feeds.py         # RSS/Atom parsing
  gather/          # one module per tool family
tests/             # httpx.MockTransport fixtures per source; no live network
```

`get_article`'s content extraction moves into `fetch_page` and is reused by both.

## Decided in conversation

- Company engineering blogs are in scope (user's call, reversing an earlier skip), from a
  top-100 tech company list that I picked.
- Nature stays in the `science` topic despite possibly gated research items (exception to the
  free-to-read rule, user's call).
- Gathering only; no Chinese summary hints.
- X and industry search groups are out (paid token).
- Approach A. `aihot` dropped.
- Generalized from AI news to tech news: category/subcategory-routed sources, `get_tech_news` replaces
  `get_ai_news` and `get_industry_signals`.

## My calls (not yet confirmed)

- Source list lives in `sources.py` as typed constants, not a YAML/TOML file, so there is no new
  parser dependency and `mypy --strict` covers it.
- Funding is `get_tech_news(subcategory="funding")` rather than a separate tool, since the
  funding feeds are the same RSS machinery.
- `list_watchlist` + `fetch_page` cover the "no stable feed" pages, so the model can still
  verify them without a paywalled tool.
- Default freshness windows follow the skill: 14 days for model releases, 10 days for feeds.
- TechCrunch is read from its RSS feed, not by scraping the category page.
- The feed list above is my selection from tested candidates, pending your edits.
- Add `pytest` as a dev dependency for the mocked-source tests.
- No relevance filter of any kind: vetted feeds are returned as published, with `source`,
  `category`, `subcategory` and `authority` on each item.
- Existing `industry_feeds`: keep NVIDIA, AWS ML, Google Cloud AI, Data Center Dynamics;
  keep Crunchbase News and TechCrunch Venture as `funding` (tech startup funding); drop
  Product Hunt (consumer product launches, not STEM-dedicated). Revisit if you disagree.
  `release_kind` and `model_id` are only set where a source states them (for example
  changelog parsers), not inferred by keyword.

## Left to the builder

- RSS parsing details (lxml vs stdlib `xml`), concurrency limit, retry policy.
- Porting the Mistral and Qwen changelog parsers (see `briefing.py` `_parse_*_changelog`).
- Exact `extra` fields per tool; description text for each tool.

## Acceptance

- `uv run pre-commit run --all-files` and `uv run pytest` pass.
- `uv run mcp dev src/tech_brief/server.py` lists all tools.
- Each tool called live once returns items, or a named error, never an exception.
- Follow-up (separate step): point `skills/daily-briefing/SKILL.md` at these tools for the
  gathering steps, leaving the CLI untouched.
