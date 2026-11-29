"""CommandResult — typed result with status, text, and optional data."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from biome_mcp.models.resource_ref import ResourceRef


class CommandStatus(StrEnum):  # dsl/models/command-status.data-contract
    OK = "ok"
    INVALID_ARGS = "invalid_args"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    PENDING_INPUT = "pending_input"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class CommandResult:  # dsl/models/command-result.data-contract
    status: CommandStatus
    text: str
    data: Any = None
    complete: bool = True
    error_code: str | None = None
    resource_links: tuple[ResourceRef, ...] = ()
    hint: str | None = None          # recovery instruction for the LLM

    @classmethod
    def ok(cls, text: str, data: Any = None) -> CommandResult:
        return cls(status=CommandStatus.OK, text=text, data=data)

    @classmethod
    def error(cls, code: str, text: str, *, hint: str | None = None) -> CommandResult:
        return cls(status=CommandStatus.FAILED, text=text, error_code=code, hint=hint)

    @classmethod
    def cancelled(cls, text: str = "") -> CommandResult:
        return cls(status=CommandStatus.CANCELLED, text=text)

    @classmethod
    def timed_out(cls, text: str = "") -> CommandResult:
        return cls(status=CommandStatus.TIMED_OUT, text=text)

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> CommandResult:
        """Create from a generic {ok, data, err} raw dict response."""
        if raw.get("ok"):
            data = raw.get("data", "")
            text = data if isinstance(data, str) else str(data)
            return cls.ok(text, data=data)
        return cls.error("E_RAW", raw.get("err") or "unknown")
