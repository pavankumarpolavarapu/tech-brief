# tech-brief

MCP server (stdio) that gathers fresh, source-linked STEM and tech updates: vetted RSS/Atom
feeds, first-party releases, papers and trending lists, routed by category so a call only
fetches what it needs. It gathers; selecting, ranking and writing stay with the model.

## Run
    uv sync
    uv run mcp dev src/tech_brief/server.py   # MCP Inspector
    uv run tech-brief                          # stdio server

## Use in Claude Code
    claude mcp add tech-brief -- uv run --directory $PWD tech-brief
(or use the included `.mcp.json`)

## Tools

| Tool | What it returns |
|------|-----------------|
| `list_categories` | The category/subcategory taxonomy with feed counts (no network). Call this first. |
| `get_tech_news` | Recent posts from the feeds in one `category` or `subcategory` (one is required). |
| `get_model_releases` | First-party model releases: lab feeds, new Hugging Face org model cards, vendor changelogs and site updates. |
| `get_github_releases` | Latest stable release per repo (defaults to the AI tooling repos; any `owner/repo`). |
| `get_trending_repos` / `get_trending_models` | Popularity signals (GitHub trending, Hugging Face trending). Never marked official. |
| `get_papers` | Newest arXiv papers by group (`ai` default, `math`, `physics`, `stats`) or a raw query. |
| `list_watchlist` / `fetch_page` | Official pages with no stable feed, and their readable text. Only watchlist hosts are fetched. |
| `get_headlines` / `get_article` / `search_stories` | Hacker News front page, a story with its linked article and comments, and search. |

Every gathering tool returns `{items, errors, fetched_at}`. Items share one shape (`title`,
`url`, `published_at`, `date_precision`, `source`, `official`, `raw_summary`, `extra`).
`raw_summary` is the source's own text, never generated. A source that fails is named in
`errors`; the rest is returned. Undated items are kept with `date_precision: "unknown"`.

Categories: `tech-news`, `software`, `cloud-infra`, `ai-ml`, `security`,
`company-engineering`, `science` (see `list_categories` for subcategories). Large categories
are cut at 15 feeds per call, whole subcategories at a time, and reported as
`truncated` with `skipped_subcategories`. Pass `category="all"` to fetch every feed with no cap.

## Adding a feed
A feed goes in `src/tech_brief/sources.py` and must pass three checks: its editorial scope is
STEM, it is free to read, and a live fetch returns current items. Generic news, consumer
gadget and deals outlets are excluded because their feeds mix in entertainment and shopping.
Do not work around sites that refuse automated fetches.

## Performance rules
Shared fetcher: 8 requests in flight, 10 s timeout, no retries, 10 minute cache with
`ETag`/`If-Modified-Since`, 2 MB body cap (8 MB for page reads). `GITHUB_TOKEN` in the server
environment lifts GitHub's unauthenticated rate limit.

## Development
    uv sync                          # installs dev tools (ruff, mypy, pytest, pre-commit)
    uv run pytest                    # offline: all sources are mocked
    uv run python scripts/smoke.py   # live check of every tool against the real network
    uv run pre-commit install        # run checks automatically on every commit
    uv run pre-commit run --all-files

Checks: whitespace/EOF/YAML/TOML hygiene, `ruff` (lint + isort + format, line length 100),
and `mypy --strict`. Config lives in `pyproject.toml` and `.pre-commit-config.yaml`.
