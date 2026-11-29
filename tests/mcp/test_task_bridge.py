"""Tests for MCP task bridge — batch progress as TaskStatusNotification."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from biome_mcp.batch.executor import ProgressCallback
from biome_mcp.models.result import CommandResult


@pytest.fixture()
def send() -> AsyncMock:
    return AsyncMock()


@pytest.fixture()
def reporter(send: AsyncMock):
    from biome_mcp.mcp.task_bridge import BatchProgressReporter
    return BatchProgressReporter(send_notification=send, task_id="task-42")


async def test_progress_reporter_sends_running_notification(reporter, send: AsyncMock):
    result = CommandResult.ok("done step")
    await reporter.on_step(step=1, total=3, step_id="s1", result=result)

    send.assert_called_once()
    notif = send.call_args[0][0]
    assert notif.method == "notifications/tasks/status"
    assert notif.params.task_id == "task-42"
    assert notif.params.status == "working"
    assert "[1/3] s1:" in notif.params.status_message


async def test_progress_reporter_sends_completed_on_last_step(reporter, send: AsyncMock):
    result = CommandResult.ok("final")
    await reporter.on_step(step=3, total=3, step_id="s3", result=result)

    notif = send.call_args[0][0]
    assert notif.params.status == "completed"
    assert "[3/3] s3:" in notif.params.status_message


async def test_progress_reporter_sends_failed_on_error(reporter, send: AsyncMock):
    result = CommandResult.error("E_TEST", "something broke")
    await reporter.on_step(step=2, total=5, step_id="s2", result=result)

    notif = send.call_args[0][0]
    assert notif.params.status == "failed"
    assert "something broke" in notif.params.status_message


async def test_progress_reporter_satisfies_protocol():
    from biome_mcp.mcp.task_bridge import BatchProgressReporter
    assert isinstance(BatchProgressReporter(AsyncMock(), "t"), ProgressCallback)


async def test_progress_reporter_timestamps_present(reporter, send: AsyncMock):
    result = CommandResult.ok("ok")
    await reporter.on_step(step=1, total=2, step_id="s1", result=result)

    notif = send.call_args[0][0]
    assert notif.params.created_at is not None
    assert notif.params.last_updated_at is not None
