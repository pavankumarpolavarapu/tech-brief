# tech-brief Gathering Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add MCP tools to `tech-brief` that gather fresh, source-linked STEM/tech updates (feeds, releases, papers, trending), routed by category and subcategory.

**Architecture:** One shared async `Fetcher` (bounded concurrency, TTL cache, conditional GET, no retries) feeds small per-family gather functions that return one `Result` shape (`items`, `errors`, `fetched_at`). Sources live in typed constants in `sources.py`. `server.py` stays a thin registry of `@mcp.tool()` wrappers; gather functions take the fetcher as an argument so tests inject `httpx.MockTransport`.

**Tech Stack:** Python >=3.10, `mcp[cli]>=2.0` (`MCPServer`), `httpx`, `lxml`, `trafilatura`; dev: `pytest`, `pytest-asyncio`, `ruff`, `mypy --strict`.

**Spec:** `docs/superpowers/specs/2026-11-26-gathering-tools-design.md` (all feed URLs, the taxonomy table and the excluded lists are there; read it first). Ported logic reference: `/home/pavankumarp/work/all-git/repos/Rion-Wu-tech/ai-daily-briefing/briefing.py` and `config.yaml` (read-only, never import).

## Global Constraints

- Async `httpx` only; reuse `lxml` and `trafilatura`. No `requests`, `bs4` or `yaml` dependency; never import or shell out to `briefing.py`.
- Strict typing (`mypy --strict` over `src`), `ruff` line length 100, tools registered with `@mcp.tool()` on the existing `mcp`.
- Never write to stdout (it carries the MCP protocol).
- Public sources only, no auth required. A timeout per request and bounded concurrency.
- Stateless: no database, no history, no files written.
- A failing source never fails a tool: it appears in `errors` and the rest is returned.
- No scoring, ranking, cross-source dedup, summary hints, or item filtering by keyword or category. Exact-URL dedup within one call stays.
- `get_tech_news` requires a category or subcategory (no "all"); hard cap 15 feeds per call; concurrency 8; 10 s per-request timeout; no retries on 4xx; 10 min cache TTL with `ETag`/`If-Modified-Since`; `limit` per feed default 5, total default 40.
- Default windows: 14 days (`hours=336`) for model releases, 10 days (`hours=240`) for feeds.
- Do not spoof the User-Agent or work around a site that refuses automated fetches; record the failure.
- Existing Hacker News tools (`get_headlines`, `get_article`, `search_stories`) keep their behavior and signatures.
- Do not modify files in the `ai-daily-briefing` repo.
- Commit steps run only with the user's go-ahead (the user has not asked for commits yet).

## Review Focus

Failure modes the spec implies but a happy-path test would miss; each has a pinned test in the owning task.

1. **Undated feed items** (the Google Developers feed has no dates): kept, `published_at=None`, `date_precision="unknown"`, never a crash or a silent drop. Tasks 3 and 5.
2. **Category larger than 15 feeds** (`cloud-infra` has 24, `company-engineering` 18): `truncated=True` plus `skipped_subcategories`, whole subcategories only. Task 5.
3. **GitHub unauthenticated rate limit** (403/429 on releases): a named error, other repos still returned; `GITHUB_TOKEN` env var used if set. Task 6.
4. **Blocked or malformed feed** (429, 406, HTML instead of XML, truncated XML): one `SourceError`, the other feeds returned. Tasks 2, 3, 5.
5. **Bad arguments** (neither category nor subcategory, unknown name, subcategory not in category, `hours<=0`, `limit<=0`): `ValueError` with the valid names in the message. Task 5.

Also pinned: hostile XML entities are not expanded and bodies over 2 MB are rejected (Task 3); tracking parameters in URLs do not defeat exact-URL dedup (Task 1).

---

## File Structure

```
src/tech_brief/
  server.py          # existing HN tools + thin @mcp.tool() wrappers (modify)
  models.py          # Item, SourceError, Result, URL/date/dedup helpers
  http.py            # Fetcher
  feeds.py           # RSS/Atom/RDF parsing
  sources.py         # Feed registry, TAXONOMY, repos, orgs, watchlist (data only)
  readable.py        # extract_text + fetch_readable (moved out of server.py)
  gather/
    __init__.py
    news.py          # get_tech_news, list_categories
    github.py        # get_github_releases, get_trending_repos
    papers.py        # get_papers
    models_hf.py     # get_trending_models, get_model_releases
    changelogs.py    # Mistral and Qwen changelog parsers
    watchlist.py     # list_watchlist, fetch_page
tests/
  conftest.py        # mock_fetcher fixture
  fixtures/          # saved feed/HTML/JSON samples
  test_*.py          # one per module
scripts/smoke.py     # manual live check, not run by pytest
```

---

### Task 1: Test scaffolding and shared models

**Files:**
- Modify: `pyproject.toml` (dev deps `pytest>=8`, `pytest-asyncio>=0.24`; `[tool.pytest.ini_options]` with `asyncio_mode = "auto"`, `testpaths = ["tests"]`)
- Create: `src/tech_brief/models.py`, `src/tech_brief/gather/__init__.py`, `tests/conftest.py`, `tests/test_models.py`

**Interfaces:**
- Produces (`models.py`):
  - `DatePrecision = Literal["time", "day", "unknown"]`
  - `class Item(TypedDict)`: `title: str`, `url: str`, `published_at: str | None`, `date_precision: DatePrecision`, `source: str`, `official: bool`, `raw_summary: str`, `extra: dict[str, Any]`
  - `class SourceError(TypedDict)`: `source: str`, `error: str`
  - `class Result(TypedDict)`: `items: list[Item]`, `errors: list[SourceError]`, `fetched_at: str`
  - `RAW_SUMMARY_MAX = 500`
  - `normalize_url(url: str) -> str` (lowercase scheme/host, drop fragment and `utm_*`/`ref` params, strip trailing slash)
  - `parse_datetime(value: str | None) -> tuple[str | None, DatePrecision]` (accepts RFC 822, ISO 8601, `YYYY-MM-DD`; returns UTC ISO `...Z`)
  - `make_item(*, title, url, source, published=None, official=False, raw_summary="", extra=None) -> Item` (strips HTML from summary, truncates to `RAW_SUMMARY_MAX`)
  - `within_hours(item: Item, hours: int, now: datetime) -> bool` (unknown dates kept; day precision compares against `(now - hours).date()`)
  - `make_result(items: list[Item], errors: list[SourceError]) -> Result` (dedups by `normalize_url`, keeps first, newest-first with undated last, sets `fetched_at`)
- `tests/conftest.py` is created empty here; the `make_fetcher` fixture is added in Task 2.

- [ ] **Step 1: Write failing tests in `tests/test_models.py`:** `test_parse_datetime_rfc822_is_time_precision`, `test_parse_datetime_date_only_is_day_precision`, `test_parse_datetime_garbage_is_unknown` (`parse_datetime("n/a") == (None, "unknown")`), `test_normalize_url_drops_tracking_and_fragment` (`https://A.com/x/?utm_source=t&id=2#top` -> `https://a.com/x?id=2`), `test_make_result_dedups_by_normalized_url`, `test_make_result_orders_newest_first_undated_last`, `test_make_item_strips_html_and_truncates_to_500`, `test_within_hours_keeps_undated_and_boundary_day`.
- [ ] **Step 2: Run** `uv run pytest tests/test_models.py -v`. Expected: FAIL (`ModuleNotFoundError: tech_brief.models`).
- [ ] **Step 3: Implement `models.py` and add the dev deps/pytest config** to `pyproject.toml`; run `uv sync`.
- [ ] **Step 4: Run** `uv run pytest tests/test_models.py -v && uv run mypy`. Expected: PASS, mypy clean.
- [ ] **Step 5: Commit** `feat: add result models and helpers`.

---

### Task 2: Fetcher (bounded, cached, conditional)

**Files:**
- Create: `src/tech_brief/http.py`, `tests/test_http.py`; extend `tests/conftest.py`

**Interfaces:**
- Produces (`http.py`):
  - `class FetchError(Exception)`: message is `"<status or exception name>: <detail>"`
  - `USER_AGENT = "Mozilla/5.0 (compatible; tech-brief/0.1)"`, `MAX_BODY_BYTES = 2_000_000`
  - `class Fetcher`: `__init__(self, *, client: httpx.AsyncClient | None = None, ttl: float = 600.0, concurrency: int = 8, timeout: float = 10.0, clock: Callable[[], float] = time.monotonic)`; `async get_bytes(self, url: str, *, params: Mapping[str, str | int] | None = None, headers: Mapping[str, str] | None = None) -> bytes`; `async get_text(...) -> str`; `async get_json(...) -> Any`; `async aclose(self) -> None`
  - `def default_fetcher() -> Fetcher` (module-level lazy singleton used by `server.py`)
- Produces (`conftest.py`): fixture `make_fetcher` returning `Callable[[dict[str, httpx.Response | Callable[[httpx.Request], httpx.Response]]], Fetcher]` backed by `httpx.MockTransport`; unmatched URL fails the test.

- [ ] **Step 1: Write failing tests:** `test_get_bytes_returns_body_and_sets_user_agent`; `test_cache_hit_within_ttl_makes_one_request` (fake clock); `test_expired_entry_sends_if_none_match_and_reuses_body_on_304`; `test_4xx_raises_fetchererror_without_retry` (assert one request, message starts `"429"`); `test_timeout_becomes_fetcherror`; `test_body_over_2mb_is_rejected`; `test_concurrency_never_exceeds_limit` (handler tracks in-flight count with `concurrency=3`, 10 parallel gets, max seen == 3).
- [ ] **Step 2: Run** `uv run pytest tests/test_http.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `Fetcher`.** `asyncio.Semaphore` for concurrency; cache keyed by `(url, sorted params)` holding body, `ETag`, `Last-Modified`, stored-at; on expiry send validators and treat 304 as a refresh; read the body with a size cap via streaming.
- [ ] **Step 4: Run** `uv run pytest tests/test_http.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add bounded caching fetcher`.

---

### Task 3: Feed parsing

**Files:**
- Create: `src/tech_brief/feeds.py`, `tests/test_feeds.py`, `tests/fixtures/{rss2.xml,atom.xml,rdf.xml,undated.xml,hostile_entities.xml}`

**Interfaces:**
- Consumes: `make_item`, `parse_datetime`, `Item` (Task 1)
- Produces: `parse_feed(body: bytes, *, source: str, official: bool = False, extra: Mapping[str, Any] | None = None) -> list[Item]`; raises `ValueError("not a feed")` when the root is not rss/feed/RDF.

- [ ] **Step 1: Write failing tests:** `test_parses_rss2_items` (title, link, `pubDate` -> `time` precision, description stripped of HTML), `test_parses_atom_link_rel_alternate_and_updated`, `test_parses_rdf_dc_date` (Schneier-style), `test_undated_items_have_unknown_precision` (Review Focus 1), `test_html_page_raises_value_error` (Review Focus 4), `test_truncated_xml_returns_items_parsed_so_far_or_raises_value_error`, `test_entities_are_not_expanded` (billion-laughs fixture yields a short summary and finishes fast), `test_extra_is_copied_onto_every_item`.
- [ ] **Step 2: Run** `uv run pytest tests/test_feeds.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement with `lxml.etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=False)`**; handle RSS 2.0, Atom and RDF namespaces; take `content:encoded`/`description`/`summary`/`content` for `raw_summary` in that order.
- [ ] **Step 4: Run** `uv run pytest tests/test_feeds.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add RSS/Atom/RDF parsing`.

---

### Task 4: Source registry, taxonomy, `list_categories`

**Files:**
- Create: `src/tech_brief/sources.py`, `src/tech_brief/gather/news.py` (only `list_categories` here), `tests/test_sources.py`
- Modify: `src/tech_brief/server.py` (register `list_categories`)

**Interfaces:**
- Produces (`sources.py`):
  - `@dataclass(frozen=True) class Feed`: `name: str`, `url: str`, `category: str`, `subcategory: str`, `official: bool = False`, `authority: Literal["official","media","community"] = "media"`, `discovery_only: bool = False`
  - `TAXONOMY: dict[str, tuple[str, ...]]` (category -> subcategories in the spec's order)
  - `FEEDS: tuple[Feed, ...]`
  - `def feeds_for(category: str | None, subcategory: str | None) -> list[Feed]`
- Produces (`news.py`): `def list_categories() -> dict[str, dict[str, int]]` (category -> subcategory -> feed count; no network).

- [ ] **Step 1: Write failing tests:** `test_every_feed_has_known_category_and_matching_subcategory`; `test_feed_urls_are_unique_https`; `test_subcategory_names_are_unique_across_categories` (so `subcategory` alone is unambiguous); `test_company_engineering_and_cloud_infra_exceed_15_feeds` (documents why the cap exists); `test_excluded_sources_are_absent` (assert none of The Verge, CNET, Gizmodo, Engadget, ReadWrite, Wired, MIT Technology Review, Product Hunt appear by name); `test_list_categories_counts_match_feeds`.
- [ ] **Step 2: Run** `uv run pytest tests/test_sources.py -v`. Expected: FAIL.
- [ ] **Step 3: Transcribe every feed** from the spec's "Feeds" and "Company engineering blogs" sections into `FEEDS`, assigning each to the category/subcategory in the taxonomy table. Also port from `config.yaml`: `ai_official` (OpenAI, Google DeepMind, Hugging Face blog -> `ai-ml/labs`, official) and `industry_feeds` minus Product Hunt (NVIDIA Blog, AWS ML Blog, Google Cloud AI, Data Center Dynamics -> `cloud-infra/hardware-infra`; Crunchbase News, TechCrunch Venture -> `tech-news/funding`, `discovery_only=True`). First-party company blogs are `official=True, authority="official"`.
- [ ] **Step 4: Run** `uv run pytest tests/test_sources.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add feed registry and taxonomy`.

---

### Task 5: `get_tech_news`

**Files:**
- Modify: `src/tech_brief/gather/news.py`, `src/tech_brief/server.py`
- Create: `tests/test_news.py`

**Interfaces:**
- Consumes: `Fetcher` (Task 2), `parse_feed` (Task 3), `feeds_for`, `TAXONOMY` (Task 4), `make_result`, `within_hours` (Task 1)
- Produces: `async def get_tech_news(fetcher: Fetcher, *, category: str | None = None, subcategory: str | None = None, hours: int = 240, limit: int = 40, per_feed: int = 5) -> NewsResult` where `NewsResult(Result)` adds `truncated: bool` and `skipped_subcategories: list[str]`. Each item's `extra` has `category`, `subcategory`, `authority`, `discovery_only`. `MAX_FEEDS_PER_CALL = 15`.

- [ ] **Step 1: Write failing tests** (feeds mocked via `make_fetcher`; temporarily monkeypatch `FEEDS` with a small fixture registry): `test_requires_category_or_subcategory`, `test_unknown_category_lists_valid_names`, `test_subcategory_must_belong_to_category`, `test_hours_and_limit_must_be_positive` (Review Focus 5); `test_only_requested_subcategory_is_fetched` (assert other feeds' URLs never requested); `test_category_over_15_feeds_truncates_whole_subcategories` (Review Focus 2: `truncated is True`, skipped names listed, at most 15 requests); `test_one_blocked_feed_becomes_error_and_others_returned` (429 and malformed XML, Review Focus 4); `test_undated_items_kept_with_unknown_precision` (Review Focus 1); `test_per_feed_and_total_limits_newest_first`; `test_items_older_than_hours_dropped`.
- [ ] **Step 2: Run** `uv run pytest tests/test_news.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Select feeds, take whole subcategories in order while the running total stays <= 15, fetch concurrently with `asyncio.gather(..., return_exceptions=True)`, parse, apply `hours`, take `per_feed` newest per feed, then `make_result`, then the total `limit`. Register `get_tech_news` in `server.py` with a docstring that lists the categories and tells the model to call `list_categories` first.
- [ ] **Step 4: Run** `uv run pytest tests/test_news.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add get_tech_news`.

---

### Task 6: GitHub releases and trending

**Files:**
- Create: `src/tech_brief/gather/github.py`, `tests/test_github.py`, `tests/fixtures/{releases.json,trending.html}`
- Modify: `src/tech_brief/sources.py` (`GITHUB_RELEASE_REPOS`: `openai/codex`, `anthropics/claude-code`, `google-gemini/gemini-cli`, `huggingface/transformers`), `server.py`

**Interfaces:**
- Produces: `async def get_github_releases(fetcher: Fetcher, *, repos: Sequence[str] | None = None, hours: int = 240) -> Result` (stable releases only; `official=True`; `extra={"repo","tag"}`; `raw_summary` is the release body); `async def get_trending_repos(fetcher: Fetcher, *, since: Literal["daily","weekly","monthly"] = "daily", language: str | None = None) -> Result` (`official=False`; `extra={"signal":"popularity","stars_today","stars","language"}`).

- [ ] **Step 1: Write failing tests:** `test_skips_draft_and_prerelease`; `test_rate_limit_403_is_named_error_and_other_repos_returned` (Review Focus 3); `test_github_token_env_adds_authorization_header` (and absent when unset); `test_invalid_repo_name_raises_value_error` (must match `owner/repo`); `test_trending_parses_repo_stars_today_language` from the fixture; `test_trending_markup_change_returns_named_error_not_exception` (page without `Box-row`).
- [ ] **Step 2: Run** `uv run pytest tests/test_github.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Releases from `https://api.github.com/repos/{repo}/releases?per_page=3`; trending from `https://github.com/trending[/{language}]?since=...` parsed with `lxml.html` XPath on `article[contains(@class,'Box-row')]`. Port the field extraction from `briefing.py:2832-2888` and `2667-2719`.
- [ ] **Step 4: Run** `uv run pytest tests/test_github.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add GitHub releases and trending tools`.

---

### Task 7: Papers and trending models

**Files:**
- Create: `src/tech_brief/gather/papers.py`, `src/tech_brief/gather/models_hf.py` (only `get_trending_models` here), `tests/test_papers.py`, `tests/test_trending_models.py`, fixtures
- Modify: `server.py`

**Interfaces:**
- Produces: `GROUP_QUERIES = {"ai": "cat:cs.AI OR cat:cs.CL OR cat:cs.LG", "math": "cat:math.*", "physics": "cat:physics.* OR cat:quant-ph", "stats": "cat:stat.*"}`; `async def get_papers(fetcher: Fetcher, *, groups: Sequence[str] | None = None, query: str | None = None, limit: int = 10) -> Result` (default groups `["ai"]`; `query` overrides groups; `limit` applies per group; `official=False`; `extra={"group"}`); `async def get_trending_models(fetcher: Fetcher, *, limit: int = 10) -> Result` (`extra={"signal":"popularity","likes","pipeline_tag","trending_score"}`, `official=False`).

- [ ] **Step 1: Write failing tests:** `test_default_group_is_ai_only` (one request, query is the ai string); `test_math_and_physics_groups_make_one_request_each_sorted_by_submitted_date_desc`; `test_query_overrides_groups`; `test_unknown_group_raises_value_error_listing_names`; `test_limit_must_be_positive`; `test_trending_models_never_marked_official` (anti-goal: popularity is not a release); `test_trending_models_maps_fields`.
- [ ] **Step 2: Run** `uv run pytest tests/test_papers.py tests/test_trending_models.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** arXiv via `https://export.arxiv.org/api/query` (`search_query`, `sortBy=submittedDate`, `sortOrder=descending`, `max_results`) parsed with `parse_feed`; HF via `https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=N`, port from `briefing.py:1998-2046`.
- [ ] **Step 4: Run** the same pytest command plus `uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add papers and trending models tools`.

---

### Task 8: `get_model_releases` (feeds, Hugging Face orgs, sitemap)

**Files:**
- Modify: `src/tech_brief/gather/models_hf.py`, `src/tech_brief/sources.py` (`MODEL_ORGS: tuple[tuple[str, str], ...]` = all 43 `(name, author)` pairs from `config.yaml:51-121`; `MODEL_RELEASE_FEEDS` = OpenAI, Google DeepMind, Hugging Face blog; `SITEMAPS` = Anthropic `https://www.anthropic.com/sitemap.xml` include `/news/`, `/research/`, `/engineering/`), `server.py`
- Create: `tests/test_model_releases.py`, fixtures (`hf_org_models.json`, `sitemap.xml`)

**Interfaces:**
- Consumes: `Fetcher`, `parse_feed`, `make_result`, `within_hours`; Task 9's `fetch_changelog_releases(fetcher, hours) -> tuple[list[Item], list[SourceError]]` (until Task 9 lands, stub returns `([], [])`).
- Produces: `async def get_model_releases(fetcher: Fetcher, *, hours: int = 336) -> Result`. Items are `official=True`; HF org items carry `extra={"release_kind":"open-weights","model_id","org"}` (`2` newest per org, within `hours`); feed items carry no `release_kind`; sitemap items are titled from the URL slug, date from `lastmod` (`day` precision).

- [ ] **Step 1: Write failing tests:** `test_hf_org_models_become_official_open_weights_items` (url `https://huggingface.co/{id}`, `published_at` from `createdAt`); `test_at_most_two_models_per_org_and_old_ones_dropped`; `test_one_org_failing_is_named_and_others_returned`; `test_release_kind_only_set_for_hf_orgs_not_keyword_guessed` (a feed item titled "Introducing GPT-9" has no `release_kind`); `test_sitemap_filters_by_include_paths_and_lastmod`; `test_trending_models_are_not_included_here` (separate tool, anti-goal).
- [ ] **Step 2: Run** `uv run pytest tests/test_model_releases.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Port `briefing.py:2047-2129` (HF orgs, sorted by `createdAt` desc) and `2599-2666` (sitemap) with `hours` replacing `model_release_max_age_days`; fetch the three feeds with `parse_feed(official=True)`.
- [ ] **Step 4: Run** `uv run pytest tests/test_model_releases.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add get_model_releases`.

---

### Task 9: Changelog parsers (Mistral, Qwen)

**Files:**
- Create: `src/tech_brief/gather/changelogs.py`, `tests/test_changelogs.py`, `tests/fixtures/{mistral_changelog.html,qwen_changelog.html}` (saved from the live pages on the day of implementation)
- Modify: `src/tech_brief/sources.py` (`MODEL_CHANGELOGS`: Mistral `https://docs.mistral.ai/resources/changelogs` parser `mistral`; QwenCloud `https://docs.qwencloud.com/changelog/models` parser `qwen`, prefixes `qwen`, `wan`), `gather/models_hf.py` (replace the Task 8 stub)

**Interfaces:**
- Produces: `parse_mistral_changelog(html: str, *, source_url: str) -> list[Item]`; `parse_qwen_changelog(html: str, *, source_url: str, include_prefixes: Sequence[str]) -> list[Item]`; `async def fetch_changelog_releases(fetcher: Fetcher, hours: int) -> tuple[list[Item], list[SourceError]]`. Items: `official=True`, `date_precision="day"`, `extra={"release_kind":"changelog","model_id"}` where the page states one.

- [ ] **Step 1: Write failing tests** against the fixtures: `test_mistral_parser_extracts_dated_entries_with_anchor_urls`; `test_qwen_parser_only_includes_configured_prefixes`; `test_qwen_parser_dates_use_month_day_year_headings`; `test_parser_returns_empty_list_on_unrecognised_markup` (no exception); `test_changelog_failure_is_named_error_and_does_not_fail_get_model_releases`.
- [ ] **Step 2: Run** `uv run pytest tests/test_changelogs.py -v`. Expected: FAIL.
- [ ] **Step 3: Port the parsers** from `briefing.py:2131-2220` (Qwen) and `2221-2302` (Mistral) from BeautifulSoup to `lxml.html` XPath; behavior must match on the fixtures.
- [ ] **Step 4: Run** `uv run pytest tests/test_changelogs.py tests/test_model_releases.py -v && uv run mypy`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add Mistral and Qwen changelog parsers`.

---

### Task 10: Readable extraction, watchlist, `fetch_page`

**Files:**
- Create: `src/tech_brief/readable.py`, `src/tech_brief/gather/watchlist.py`, `tests/test_readable.py`, `tests/test_watchlist.py`
- Modify: `src/tech_brief/server.py` (move `_extract_text` and `_fetch_content` out; `get_article` keeps its signature and output), `src/tech_brief/sources.py` (`WATCHLIST: tuple[WatchEntry, ...]` with `@dataclass(frozen=True) class WatchEntry(name, url, kind: Literal["model_pages","product_pages","industry"], country: str, category: str = "")`, ported from `config.yaml:122-182` and `23-33`)

**Interfaces:**
- Produces: `extract_text(page: str) -> str | None`; `async def fetch_readable(fetcher: Fetcher, url: str, max_chars: int) -> dict[str, Any]` (same `content`/`content_truncated`/`content_error` keys as today); `def list_watchlist(kind: str | None = None) -> list[dict[str, str]]` (no network); `async def fetch_page(fetcher: Fetcher, *, url: str, max_chars: int = 8000) -> dict[str, Any]` which raises `ValueError` unless the URL's host matches a `WATCHLIST` host.

- [ ] **Step 1: Write failing tests:** `test_extract_text_uses_trafilatura_then_article_fallback`; `test_fetch_readable_never_raises` (403, non-HTML, JS-only page -> `content_error`); `test_get_article_output_unchanged` (golden dict for a mocked HN item, proving the refactor); `test_list_watchlist_filters_by_kind`; `test_fetch_page_rejects_url_outside_watchlist_hosts` and `test_fetch_page_rejects_non_http_scheme`; `test_max_chars_is_clamped_to_500_50000`.
- [ ] **Step 2: Run** `uv run pytest tests/test_readable.py tests/test_watchlist.py -v`. Expected: FAIL.
- [ ] **Step 3: Move the extraction code unchanged** into `readable.py`, route `get_article` through `fetch_readable`, and implement the watchlist tools.
- [ ] **Step 4: Run** `uv run pytest -v && uv run mypy`. Expected: all PASS.
- [ ] **Step 5: Commit** `feat: add watchlist tools and share readable extraction`.

---

### Task 11: Registration check, smoke script, docs, acceptance

**Files:**
- Create: `scripts/smoke.py`, `tests/test_server.py`
- Modify: `README.md`

- [ ] **Step 1: Write failing test** `test_server_registers_expected_tools` (via the `MCPServer`'s public tool listing) asserting exactly: `get_headlines`, `get_article`, `search_stories`, `list_categories`, `get_tech_news`, `get_model_releases`, `get_github_releases`, `get_trending_repos`, `get_trending_models`, `get_papers`, `list_watchlist`, `fetch_page`; and `test_no_tool_writes_to_stdout` (capture stdout while calling `list_categories` and a mocked `get_tech_news`).
- [ ] **Step 2: Run** `uv run pytest tests/test_server.py -v`. Expected: FAIL until all wrappers exist (they should by now; fix any gap).
- [ ] **Step 3: Write `scripts/smoke.py`** that calls each gather function once against the live network via `default_fetcher()` and prints, per tool, item count and error names (never raises). Add a README section: tool list, categories (point at `list_categories`), the vetting rule for new feeds, performance rules.
- [ ] **Step 4: Verify acceptance:** `uv run pre-commit run --all-files` passes; `uv run pytest` passes; `uv run mcp dev src/tech_brief/server.py` lists all 12 tools; `uv run python scripts/smoke.py` shows items or named errors for every tool and no traceback. Record any feed that now returns zero items in the final report.
- [ ] **Step 5: Commit** `docs: document tools and add smoke script`.

---

## Self-Review

- **Spec coverage:** common result shape (T1), fetcher and performance rules (T2, T5), taxonomy and routing (T4, T5), STEM vetting and exclusions (T4 test), all nine new tools plus `list_categories` (T4-T10), `get_article` extraction reuse (T10), acceptance list (T11). Follow-up (pointing `SKILL.md` at the tools) is deliberately outside this plan.
- **Types:** `Fetcher`, `Item`, `Result`, `Feed`, `feeds_for`, `parse_feed`, `fetch_changelog_releases` use the same names and signatures wherever consumed.
- **Spec inconsistency resolved:** the spec's tool table says `get_papers` defaults to the AI categories with any arXiv query, and its taxonomy note names arXiv groups `ai/math/physics/stats`. Plan: groups default `["ai"]`, `query` overrides; math and physics are opt-in.
- **Left to the builder:** HTML-to-text for summaries (any stdlib/lxml approach), exact docstrings, fixture contents, and the cache data structure.
