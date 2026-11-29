"""MCP task bridge: reports batch progress as TaskStatusNotification."""
# dsl/models/task-state.data-contract

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from mcp.types import TaskStatusNotification, TaskStatusNotificationParams

from biome_mcp.models.result import CommandResult, CommandStatus


class BatchProgressReporter:
    """Implements ProgressCallback protocol; sends MCP TaskStatusNotification per step."""

    def __init__(self, send_notification: Any, task_id: str) -> None:
        self._send = send_notification
        self._task_id = task_id
        self._created_at = datetime.now(UTC).isoformat()

    async def on_step(
        self, step: int, total: int, step_id: str, result: CommandResult,
    ) -> None:
        is_final = step == total
        if result.status != CommandStatus.OK:
            state = "failed"
        elif is_final:
            state = "completed"
        else:
            state = "working"

        message = f"[{step}/{total}] {step_id}: {result.text[:80]}"
        now = datetime.now(UTC).isoformat()

        await self._send(TaskStatusNotification(
            params=TaskStatusNotificationParams(
                task_id=self._task_id,
                status=state,
                status_message=message,
                created_at=self._created_at,
                last_updated_at=now,
                ttl=None,
            ),
        ))
