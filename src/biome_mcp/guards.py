"""Pre-call guard chain — enforces CommandDescriptor.requires and custom policies."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from biome_mcp.models.descriptor import CommandDescriptor


@dataclass(frozen=True, slots=True)
class GuardResult:  # dsl/models/guard-result.data-contract
    allowed: bool
    reason: str = ""


@runtime_checkable
class GuardProvider(Protocol):
    async def check(self, descriptor: CommandDescriptor, args: dict[str, Any]) -> GuardResult: ...


class RequiresGuard:
    """Checks that all descriptor.requires capabilities are active."""

    def __init__(self, capabilities: frozenset[str]) -> None:
        self._caps = capabilities

    async def check(self, descriptor: CommandDescriptor, args: dict[str, Any]) -> GuardResult:
        missing = descriptor.requires - self._caps
        if missing:
            names = ", ".join(sorted(missing))
            return GuardResult(allowed=False, reason=f"missing capabilities: {names}")
        return GuardResult(allowed=True)


async def run_guards(
    guards: Sequence[GuardProvider],
    descriptor: CommandDescriptor,
    args: dict[str, Any],
) -> GuardResult:
    for guard in guards:
        result = await guard.check(descriptor, args)
        if not result.allowed:
            return result
    return GuardResult(allowed=True)
