"""Manual live check: call every gathering tool once against the real network.

Not run by pytest. Usage: uv run python scripts/smoke.py
Prints, per tool, the item count and the names of any sources that failed. A tool that raises
is reported and the run continues; the exit code is 1 if any tool raised or returned nothing.
"""

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from tech_brief.gather.github import get_github_releases, get_trending_repos
from tech_brief.gather.models_hf import get_model_releases, get_trending_models
from tech_brief.gather.news import get_tech_news, list_categories
from tech_brief.gather.papers import get_papers
from tech_brief.gather.watchlist import fetch_page, list_watchlist
from tech_brief.http import Fetcher

Check = tuple[str, Callable[[Fetcher], Awaitable[Any]]]


async def _static(value: Any) -> Any:
    return value


CHECKS: list[Check] = [
    ("list_categories", lambda f: _static({"items": list(list_categories())})),
    ("list_watchlist", lambda f: _static({"items": list_watchlist()})),
    ("get_tech_news[tech-news/general]", lambda f: get_tech_news(f, subcategory="general")),
    ("get_tech_news[security]", lambda f: get_tech_news(f, category="security", hours=72)),
    ("get_tech_news[science]", lambda f: get_tech_news(f, category="science", hours=240)),
    ("get_model_releases", lambda f: get_model_releases(f)),
    ("get_github_releases", lambda f: get_github_releases(f, hours=720)),
    ("get_trending_repos", lambda f: get_trending_repos(f)),
    ("get_trending_models", lambda f: get_trending_models(f)),
    ("get_papers[ai,math]", lambda f: get_papers(f, groups=["ai", "math"], limit=3)),
    (
        "fetch_page[anthropic news]",
        lambda f: fetch_page(f, url="https://www.anthropic.com/news", max_chars=500),
    ),
]


async def main() -> int:
    fetcher = Fetcher()
    failed = False
    for name, run in CHECKS:
        started = time.monotonic()
        try:
            result = await run(fetcher)
        except Exception as exc:  # report and continue
            print(f"{name:34} RAISED {type(exc).__name__}: {exc}")
            failed = True
            continue
        items = result.get("items", [result] if "content" in result else [])
        errors = [e["source"] for e in result.get("errors", [])]
        if "content_error" in result:
            errors.append(result["content_error"])
        extra = " truncated" if result.get("truncated") else ""
        print(
            f"{name:34} {len(items):4} items  {time.monotonic() - started:4.1f}s"
            f"{extra}  errors={errors or '-'}"
        )
        failed = failed or not items
    await fetcher.aclose()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
