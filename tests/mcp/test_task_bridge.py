"""Inline progress uses the current request's progress reporter."""

from unittest.mock import AsyncMock

from biome_mcp.batch.executor import ProgressCallback
from biome_mcp.mcp.task_bridge import RequestProgressReporter
from biome_mcp.models.result import CommandResult


async def test_step_reports_position_and_status():
    send = AsyncMock()
    reporter = RequestProgressReporter(send)
    assert isinstance(reporter, ProgressCallback)
    await reporter.on_step(1, 3, "inspect", CommandResult.ok("payload"))
    send.assert_awaited_once_with(1, 3, "inspect: ok")
