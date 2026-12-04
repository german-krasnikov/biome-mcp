"""Report inline batch steps through the active FastMCP request."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from biome_mcp.models.result import CommandResult


class RequestProgressReporter:
    """Forward inline batch progress through the active FastMCP Context."""

    def __init__(self, report_progress: Callable[[float, float, str], Awaitable[None]]) -> None:
        self._report = report_progress

    async def on_step(
        self, step: int, total: int, step_id: str, result: CommandResult,
    ) -> None:
        await self._report(step, total, f"{step_id}: {result.status.value}")
