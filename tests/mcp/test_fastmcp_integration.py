"""Public FastMCP client and server contracts."""

import fastmcp
import pytest

from biome_mcp.mcp.compose import CompactMCP
from biome_mcp.mcp.server import run_server
from biome_mcp.mcp.skills import BATCH_GUIDE, register_skills
from biome_mcp.metrics import MetricsCollector


async def test_native_batch_skill_and_compatibility_resources():
    from fastmcp.skills.client import SkillsClientExtension

    server = fastmcp.FastMCP("engine")
    register_skills(server, catalog_text="scene: inspect", namespace_help={"scene": "Scene help"})
    async with fastmcp.Client(server, extensions=[SkillsClientExtension()]) as client:
        assert [s.frontmatter.name for s in await client.list_skills()] == ["biome-batch"]
        skill = await client.read_skill("skill://biome-batch/SKILL.md")
        assert BATCH_GUIDE.strip() in skill.files["SKILL.md"].decode()
        assert (await client.read_resource("biome://catalog"))[0].text == "scene: inspect"
        guide = await client.get_prompt("namespace_guide", {"namespace": "scene"})
        assert guide.messages[0].content.text == "Scene help"


@pytest.mark.parametrize("mode", ["stdio", "http", "sse"])
async def test_native_runner_forwards_transport_options(monkeypatch, mode):
    from unittest.mock import AsyncMock

    server = fastmcp.FastMCP("engine")
    run = AsyncMock()
    monkeypatch.setattr(server, "run_async", run)
    await run_server(server, mode, show_banner=False)
    run.assert_awaited_once_with(transport=mode, show_banner=False)


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
async def test_native_server_over_fastmcp_client(mode):
    from biome_mcp.mcp.metrics import ToolMetrics

    metrics = MetricsCollector()
    server = CompactMCP(
        "engine",
        middleware=[ToolMetrics(metrics)],
        cache_ttl=1,
        cache_scope="private",
    )

    @server.tool(output_schema=None)
    def inspect_item(value: str) -> str:
        return value

    async with fastmcp.Client(server, mode=mode) as client:
        listing = await client.list_tools_mcp()
        assert [tool.name for tool in listing.tools] == ["inspect_item"]
        if mode != "legacy":
            assert client.protocol_version == mode
            assert (listing.ttl_ms, listing.cache_scope) == (1000, "private")
        assert (await client.call_tool("inspect_item", {"value": "ok"})).content[0].text == "ok"
        failed = await client.call_tool("inspect_item", {}, raise_on_error=False)
        assert failed.is_error
    snap = metrics.snapshot()
    assert snap["counters"]["mcp.tools/call.requests"] == 2
    assert snap["counters"]["mcp.tools/call.errors"] == 1
    assert snap["observations"]["mcp.tools/call.duration_ms"]["n"] == 2
    assert snap["observations"]["mcp.tools/list.count"]["avg"] == 1


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
async def test_conditional_plain_reads_require_a_matching_client_validator(mode):
    from mcp_types import ToolAnnotations

    state = {"value": "first", "reads": 0}
    server = CompactMCP("engine", etag_cache=True)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True), output_schema=None)
    def read_value() -> str:
        state["reads"] += 1
        return state["value"]

    async with fastmcp.Client(server, mode=mode) as client:
        first = await client.call_tool("read_value")
        tag = first.meta["dev.biome/etag"]
        second = await client.call_tool("read_value")
        assert second.content[0].text == "first"
        condition = {"dev.biome/ifNoneMatch": tag}
        unchanged = await client.call_tool("read_value", meta=condition)
        assert unchanged.content[0].text == f"not_modified etag={tag}"
        state["value"] = "new"
        changed = await client.call_tool("read_value", meta=condition)
        assert changed.content[0].text == "new"
        assert changed.meta["dev.biome/etag"] != tag
        assert state["reads"] == 4


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
async def test_compact_dispatch_keeps_progress_on_one_client_request(mode):
    from fastmcp import Context
    from fastmcp.server.middleware import Middleware

    from biome_mcp.batch.executor import BatchExecutor
    from biome_mcp.batch.parser import parse_batch
    from biome_mcp.mcp.agent_surface import AGENT_TOOLS, AgentMCP
    from biome_mcp.mcp.metrics import ToolMetrics
    from biome_mcp.mcp.task_bridge import RequestProgressReporter
    from biome_mcp.models.result import CommandResult

    metrics = MetricsCollector()

    class ObserveTools(Middleware):
        async def on_call_tool(self, context, call_next):
            dispatched.append(context.message.name)
            return await call_next(context)

    dispatched = []
    server = AgentMCP(
        "engine",
        catalog={"batch": {"effect": "RW", "args": {}, "category": "engine", "summary": "batch"}},
        compact=True,
        middleware=[ToolMetrics(metrics), ObserveTools()],
    )
    server.register_agent_tools()
    progress = []

    async def handler(name, args):
        return CommandResult.ok("done")

    @server.tool(output_schema=None)
    async def batch(ctx: Context) -> str:
        reporter = RequestProgressReporter(ctx.report_progress)
        await BatchExecutor(handler, on_progress=reporter).run(parse_batch("a\nb"))
        return "done"

    async def receive(step, total, message):
        progress.append((step, total))

    async with fastmcp.Client(server, mode=mode) as client:
        tools = await client.list_tools()
        assert {tool.name for tool in tools} == AGENT_TOOLS
        assert all(tool.output_schema is None for tool in tools)
        result = await client.call_tool(
            "edit_game_tool", {"tool": "batch"}, progress_handler=receive,
        )
        assert result.content[0].text == "done"
    assert metrics.snapshot()["counters"]["mcp.tools/call.requests"] == 1
    assert metrics.snapshot()["observations"]["mcp.tools/list.count"]["avg"] == len(AGENT_TOOLS)
    assert progress == [(1, 2), (2, 2)]
    assert dispatched == ["edit_game_tool", "batch"]


async def test_compact_dispatch_honors_target_tool_middleware():
    from fastmcp.exceptions import ToolError
    from fastmcp.server.middleware import Middleware

    from biome_mcp.mcp.agent_surface import AgentMCP
    from biome_mcp.mcp.metrics import ToolMetrics

    class DenyMutation(Middleware):
        async def on_call_tool(self, context, call_next):
            if context.message.name == "change":
                raise ToolError("write denied")
            return await call_next(context)

    metrics = MetricsCollector()
    server = AgentMCP(
        "engine",
        catalog={
            "change": {"effect": "RW", "args": {}, "category": "engine", "summary": "Change it"},
        },
        compact=True,
        middleware=[ToolMetrics(metrics), DenyMutation()],
    )
    server.register_agent_tools()
    changes = []

    @server.tool(output_schema=None)
    def change() -> str:
        changes.append("changed")
        return "changed"

    async with fastmcp.Client(server) as client:
        result = await client.call_tool(
            "edit_game_tool", {"tool": "change"}, raise_on_error=False,
        )
    assert result.is_error
    assert result.content[0].text == "write denied"
    assert changes == []
    counters = metrics.snapshot()["counters"]
    assert counters["mcp.tools/call.requests"] == 1
    assert counters["mcp.tools/call.errors"] == 1
