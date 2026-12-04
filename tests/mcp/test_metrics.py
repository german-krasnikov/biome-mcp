from asyncio import CancelledError
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastmcp import Client
from fastmcp.server.middleware.caching import ResponseCachingMiddleware

from biome_mcp.mcp.agent_surface import AgentMCP
from biome_mcp.mcp.metrics import ToolMetrics
from biome_mcp.metrics import MetricsCollector


@pytest.mark.parametrize("error,counter", [(CancelledError, "cancelled"), (ValueError, "errors")])
async def test_failed_dispatch_records_latency_and_preserves_exception(error, counter):
    metrics = MetricsCollector()
    dispatch = ToolMetrics(metrics)
    ctx = SimpleNamespace(method="tools/call", request_id=0)
    with pytest.raises(error):
        await dispatch.on_call_tool(ctx, AsyncMock(side_effect=error))

    snap = metrics.snapshot()
    assert snap["counters"] == {"mcp.tools/call.requests": 1, f"mcp.tools/call.{counter}": 1}
    assert snap["observations"]["mcp.tools/call.duration_ms"]["n"] == 1


@pytest.mark.parametrize("lookup_first", [False, True])
async def test_descriptor_and_public_list_share_a_cache_without_changing_the_view(lookup_first):
    metrics = MetricsCollector()
    server = AgentMCP(
        "catalog", compact=True, catalog={"item": {}},
        middleware=[ToolMetrics(metrics), ResponseCachingMiddleware()],
    )

    @server.tool()
    def item() -> int:
        return 1

    server.register_agent_tools()
    if lookup_first:
        # A high-level MCP client may fetch schemas automatically on its first
        # call. Dispatch directly to exercise a genuinely cold descriptor lookup.
        await server.call_tool("tool_help", {"tool": "item", "full": True})
        assert "mcp.tools/list.requests" not in metrics.snapshot()["counters"]
    async with Client(server) as client:
        assert len(await client.list_tools()) == 4
        card = await client.call_tool_mcp("tool_help", {"tool": "item", "full": True})
        assert not card.is_error
        assert len(await client.list_tools()) == 4

    snapshot = metrics.snapshot()
    counters = snapshot["counters"]
    assert counters["mcp.tools/list.requests"] == 2
    assert counters["mcp.tools/call.requests"] == (2 if lookup_first else 1)
    assert snapshot["observations"]["mcp.tools/list.count"]["avg"] == 4
