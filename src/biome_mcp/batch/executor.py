"""Batch executor — sequential execution with variable binding."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from biome_mcp.batch.model import BatchDocument, LexicalKind, ParsedCommand, StepRef
from biome_mcp.errors import BiomeError, ErrorCode
from biome_mcp.models.result import CommandResult, CommandStatus

CommandHandler = Callable[[str, dict[str, object]], Any]  # async (name, args) → result


@runtime_checkable
class ProgressCallback(Protocol):
    async def on_step(
        self, step: int, total: int, step_id: str, result: CommandResult,
    ) -> None: ...


class OnError(StrEnum):  # dsl/models/on-error.data-contract
    STOP = "stop"
    CONTINUE = "continue"


@dataclass(frozen=True, slots=True)
class StepResult:  # dsl/models/step-result.data-contract
    step_id: str
    result: CommandResult
    resolved_args: dict[str, object] = field(default_factory=dict)


def resolve_ref(
    step_id: str, field_name: str | None, ctx: Mapping[str, Any],
) -> Any:
    if step_id not in ctx:
        raise BiomeError(ErrorCode.INVALID_ARGUMENTS, f"ref ${step_id}: step not found")
    data = ctx[step_id]
    if field_name is None:
        return data
    if not isinstance(data, Mapping):
        msg = f"ref ${step_id}.{field_name}: data is not a mapping"
        raise BiomeError(ErrorCode.INVALID_ARGUMENTS, msg)
    if field_name not in data:
        msg = f"ref ${step_id}.{field_name}: field not found"
        raise BiomeError(ErrorCode.INVALID_ARGUMENTS, msg)
    return data[field_name]


def _resolve_args(
    cmd: ParsedCommand, ctx: Mapping[str, Any],
) -> dict[str, object]:
    resolved: dict[str, object] = {}
    for arg in cmd.args:
        if arg.kind == LexicalKind.REF:
            ref: StepRef = arg.value
            resolved[arg.key] = resolve_ref(ref.step_id, ref.field, ctx)
        else:
            resolved[arg.key] = arg.value
    return resolved


class BatchExecutor:
    def __init__(
        self,
        handler: CommandHandler,
        *,
        on_error: OnError = OnError.STOP,
        on_progress: ProgressCallback | None = None,
    ) -> None:
        self._handler = handler
        self._on_error = on_error
        self._on_progress = on_progress

    async def run(self, doc: BatchDocument) -> list[StepResult]:
        ctx: dict[str, Any] = {}
        results: list[StepResult] = []
        total = len(doc.commands)
        for cmd in doc.commands:
            resolved = _resolve_args(cmd, ctx)
            result = await self._handler(cmd.name, resolved)
            ctx[cmd.step_id] = result.data
            step_result = StepResult(
                step_id=cmd.step_id, result=result, resolved_args=resolved,
            )
            results.append(step_result)
            if self._on_progress:
                await self._on_progress.on_step(
                    len(results), total, cmd.step_id, result,
                )
            if result.status != CommandStatus.OK and self._on_error == OnError.STOP:
                break
        return results
