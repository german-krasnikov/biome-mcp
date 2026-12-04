from asyncio import CancelledError
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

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
