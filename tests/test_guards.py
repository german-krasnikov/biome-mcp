"""Guard provider tests — requires enforcement."""

from __future__ import annotations

import pytest

from biome_mcp.guards import GuardResult, RequiresGuard, run_guards
from biome_mcp.models.descriptor import CommandDescriptor, CommandEffect


def _desc(name: str = "test.cmd", requires: frozenset[str] = frozenset()) -> CommandDescriptor:
    return CommandDescriptor(
        name=name, namespace="test", summary="test",
        params=(), requires=requires,
    )


@pytest.mark.asyncio
async def test_requires_guard_allows_when_caps_present():
    guard = RequiresGuard(capabilities=frozenset({"gpu", "network"}))
    result = await guard.check(_desc(requires=frozenset({"gpu"})), {})
    assert result.allowed


@pytest.mark.asyncio
async def test_requires_guard_denies_when_caps_missing():
    guard = RequiresGuard(capabilities=frozenset({"gpu"}))
    result = await guard.check(_desc(requires=frozenset({"gpu", "network"})), {})
    assert not result.allowed
    assert "network" in result.reason


@pytest.mark.asyncio
async def test_requires_guard_allows_empty_requires():
    guard = RequiresGuard(capabilities=frozenset())
    result = await guard.check(_desc(requires=frozenset()), {})
    assert result.allowed


@pytest.mark.asyncio
async def test_run_guards_all_pass():
    g1 = RequiresGuard(capabilities=frozenset({"a", "b"}))
    g2 = RequiresGuard(capabilities=frozenset({"a", "b"}))
    result = await run_guards([g1, g2], _desc(requires=frozenset({"a"})), {})
    assert result.allowed


@pytest.mark.asyncio
async def test_run_guards_first_deny_stops():
    g1 = RequiresGuard(capabilities=frozenset())
    g2 = RequiresGuard(capabilities=frozenset({"a"}))
    result = await run_guards([g1, g2], _desc(requires=frozenset({"a"})), {})
    assert not result.allowed


@pytest.mark.asyncio
async def test_run_guards_empty_chain():
    result = await run_guards([], _desc(requires=frozenset({"a"})), {})
    assert result.allowed


@pytest.mark.asyncio
async def test_custom_guard_protocol():
    """Any object with async check(descriptor, args) works."""
    class WriteBlocker:
        async def check(self, descriptor: CommandDescriptor, args: dict) -> GuardResult:
            if descriptor.effect == CommandEffect.WRITE:
                return GuardResult(allowed=False, reason="writes blocked")
            return GuardResult(allowed=True)

    desc = _desc()
    write_desc = CommandDescriptor(
        name="scene.delete", namespace="scene", summary="delete",
        params=(), effect=CommandEffect.WRITE, requires=frozenset(),
    )
    blocker = WriteBlocker()
    assert (await blocker.check(desc, {})).allowed
    assert not (await blocker.check(write_desc, {})).allowed
