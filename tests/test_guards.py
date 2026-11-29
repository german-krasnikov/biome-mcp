"""Guard provider tests — requires enforcement."""

from __future__ import annotations

import pytest

from biome_mcp.guards import GuardAction, GuardResult, RequiresGuard, ScopeGuard, run_guards
from biome_mcp.models.descriptor import CommandDescriptor, CommandEffect


def _desc(
    name: str = "test.cmd",
    requires: frozenset[str] = frozenset(),
    namespace: str = "test",
) -> CommandDescriptor:
    return CommandDescriptor(
        name=name, namespace=namespace, summary="test",
        params=(), requires=requires,
    )


# --- GuardAction enum ---

def test_guard_action_values():
    assert GuardAction.ALLOW == "allow"
    assert GuardAction.DENY == "deny"
    assert GuardAction.ASK == "ask"


# --- GuardResult tri-state ---

def test_guard_result_default_is_allow():
    r = GuardResult()
    assert r.action == GuardAction.ALLOW
    assert r.allowed
    assert r.reason == ""
    assert r.elicit_prompt is None


def test_guard_result_deny():
    r = GuardResult(action=GuardAction.DENY, reason="blocked")
    assert not r.allowed
    assert r.reason == "blocked"


def test_guard_result_ask():
    r = GuardResult(action=GuardAction.ASK, elicit_prompt="Confirm delete?")
    assert not r.allowed
    assert r.elicit_prompt == "Confirm delete?"


# --- RequiresGuard ---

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


# --- run_guards chain ---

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
                return GuardResult(action=GuardAction.DENY, reason="writes blocked")
            return GuardResult()

    desc = _desc()
    write_desc = CommandDescriptor(
        name="scene.delete", namespace="scene", summary="delete",
        params=(), effect=CommandEffect.WRITE, requires=frozenset(),
    )
    blocker = WriteBlocker()
    assert (await blocker.check(desc, {})).allowed
    assert not (await blocker.check(write_desc, {})).allowed


@pytest.mark.asyncio
async def test_run_guards_ask_stops_chain():
    """ASK action stops chain like DENY."""
    class AskGuard:
        async def check(self, descriptor: CommandDescriptor, args: dict) -> GuardResult:
            return GuardResult(action=GuardAction.ASK, elicit_prompt="Are you sure?")

    g_ask = AskGuard()
    g_pass = RequiresGuard(capabilities=frozenset({"a"}))
    result = await run_guards([g_ask, g_pass], _desc(requires=frozenset({"a"})), {})
    assert not result.allowed
    assert result.action == GuardAction.ASK
    assert result.elicit_prompt == "Are you sure?"


# --- ScopeGuard ---

@pytest.mark.asyncio
async def test_scope_guard_allows_in_scope():
    guard = ScopeGuard(allowed_namespaces=frozenset({"scene", "asset"}))
    result = await guard.check(_desc(namespace="scene"), {})
    assert result.allowed


@pytest.mark.asyncio
async def test_scope_guard_denies_out_of_scope():
    guard = ScopeGuard(allowed_namespaces=frozenset({"asset"}))
    result = await guard.check(_desc(namespace="scene"), {})
    assert not result.allowed
    assert "scene" in result.reason


@pytest.mark.asyncio
async def test_scope_guard_empty_allows_all():
    guard = ScopeGuard(allowed_namespaces=frozenset())
    result = await guard.check(_desc(namespace="scene"), {})
    assert result.allowed
