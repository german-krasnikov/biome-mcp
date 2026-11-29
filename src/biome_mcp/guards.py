"""Pre-call guard chain — enforces CommandDescriptor.requires and custom policies."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from biome_mcp.models.descriptor import CommandDescriptor


class GuardAction(StrEnum):  # dsl/models/guard-action.data-contract
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"


@dataclass(frozen=True, slots=True)
class GuardResult:  # dsl/models/guard-result.data-contract
    action: GuardAction = GuardAction.ALLOW
    reason: str = ""
    elicit_prompt: str | None = None

    @property
    def allowed(self) -> bool:
        return self.action == GuardAction.ALLOW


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
            return GuardResult(action=GuardAction.DENY, reason=f"missing capabilities: {names}")
        return GuardResult()


class ScopeGuard:
    """Checks that command namespace is in the allowed set."""

    def __init__(self, allowed_namespaces: frozenset[str]) -> None:
        self._allowed = allowed_namespaces

    async def check(self, descriptor: CommandDescriptor, args: dict[str, Any]) -> GuardResult:
        if self._allowed and descriptor.namespace not in self._allowed:
            return GuardResult(
                action=GuardAction.DENY,
                reason=f"namespace {descriptor.namespace!r} not in scope",
            )
        return GuardResult()


class SchemaGuard:
    """Validates args against descriptor.params (required + type check).

    # dsl/models/schema-guard.data-contract
    """

    # Primitive types where isinstance check is reliable
    _PRIMITIVE = (str, int, float, bool)

    async def check(self, descriptor: CommandDescriptor, args: dict[str, Any]) -> GuardResult:
        violations: list[str] = []
        for p in descriptor.params:
            if p.name not in args:
                if p.required:
                    violations.append(f"missing {p.name}")
            elif p.param_type in self._PRIMITIVE:
                val = args[p.name]
                if not isinstance(val, p.param_type):
                    violations.append(
                        f"expected {p.param_type.__name__} got {type(val).__name__} for {p.name}"
                    )

        if not violations:
            return GuardResult()

        reason = f"INVALID_ARGUMENTS: {'; '.join(violations)}"
        required_parts = [
            f"{p.name}=<{p.param_type.__name__}>"
            for p in descriptor.params
            if p.required
        ]
        elicit = f"{descriptor.name} {' '.join(required_parts)}"
        return GuardResult(action=GuardAction.DENY, reason=reason, elicit_prompt=elicit)


async def run_guards(
    guards: Sequence[GuardProvider],
    descriptor: CommandDescriptor,
    args: dict[str, Any],
) -> GuardResult:
    for guard in guards:
        result = await guard.check(descriptor, args)
        if not result.allowed:
            return result
    return GuardResult()
