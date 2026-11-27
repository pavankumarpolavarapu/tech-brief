import sys

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from tech_brief import server, sources
from tech_brief.server import mcp
from tech_brief.sources import Feed

EXPECTED_TOOLS = {
    "get_headlines",
    "get_article",
    "search_stories",
    "list_categories",
    "get_tech_news",
    "get_model_releases",
    "get_github_releases",
    "get_trending_repos",
    "get_trending_models",
    "get_papers",
    "list_watchlist",
    "fetch_page",
}


async def test_server_registers_expected_tools():
    tools = await mcp.list_tools()
    assert {t.name for t in tools} == EXPECTED_TOOLS


async def test_every_tool_has_a_description():
    for tool in await mcp.list_tools():
        assert tool.description and len(tool.description) > 20, tool.name


async def test_tool_parameters_match_the_design():
    schemas = {t.name: set(t.input_schema["properties"]) for t in await mcp.list_tools()}
    assert schemas["get_tech_news"] == {"category", "subcategory", "hours", "limit"}
    assert schemas["get_papers"] == {"groups", "query", "limit"}
    assert schemas["get_github_releases"] == {"repos", "hours"}
    assert schemas["fetch_page"] == {"url", "max_chars"}
    assert schemas["list_categories"] == set()


async def test_no_tool_writes_to_stdout(monkeypatch, make_fetcher, capsys):
    feed = Feed("A1", "https://a1.test/feed", "cat-a", "sub-1")
    monkeypatch.setattr(sources, "FEEDS", (feed,))
    monkeypatch.setattr(sources, "TAXONOMY", {"cat-a": ("sub-1",)})
    body = b"<rss version='2.0'><channel><item><title>t</title><link>https://x.test/1</link></item></channel></rss>"
    fetcher = make_fetcher({feed.url: httpx.Response(200, content=body)})
    monkeypatch.setattr(server, "default_fetcher", lambda: fetcher)
    capsys.readouterr()
    await mcp.call_tool("list_categories", {})
    result = await mcp.call_tool("get_tech_news", {"category": "cat-a"})
    assert "https://x.test/1" in str(result)
    assert capsys.readouterr().out == ""


async def test_bad_arguments_are_deliberate_tool_errors_naming_valid_values():
    with pytest.raises(ToolError, match="category or subcategory.*tech-news"):
        await mcp.call_tool("get_tech_news", {})
    with pytest.raises(ToolError, match="biology.*ai.*math"):
        await mcp.call_tool("get_papers", {"groups": ["biology"]})
    with pytest.raises(ToolError, match="model_pages.*product_pages"):
        await mcp.call_tool("list_watchlist", {"kind": "nope"})
    with pytest.raises(ToolError, match="watchlist"):
        await mcp.call_tool("fetch_page", {"url": "https://example.org/x"})


async def test_stdio_server_speaks_clean_mcp_and_lists_tools():
    params = StdioServerParameters(command=sys.executable, args=["-m", "tech_brief.server"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == EXPECTED_TOOLS
        listing = await session.call_tool("list_categories", {})
        assert not listing.is_error
        bad = await session.call_tool("get_tech_news", {})
        assert bad.is_error
        text = bad.content[0].text
        assert "category or subcategory" in text and "tech-news" in text  # not masked
