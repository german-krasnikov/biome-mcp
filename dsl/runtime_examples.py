"""Runtime adapters for the handwritten service examples."""

from __future__ import annotations

import asyncio
import json
import struct
from contextlib import AsyncExitStack
from io import StringIO
from unittest.mock import AsyncMock, Mock, patch

from biome_mcp.circuit_breaker import CircuitBreaker
from biome_mcp.cli.follow import follow_loop
from biome_mcp.cli.follow_policy import FollowPolicy, _default_is_done
from biome_mcp.models.result import CommandResult, CommandStatus
from biome_mcp.transport.persistent import TcpSession, get_active_session


def completion(text: str) -> bool:
    return _default_is_done(CommandResult.ok(text))


async def follow(
    results: list[str],
    max_polls: int | None = None,
    max_retries: int = 0,
    interval: float = 0,
    interval_bounds: list[float] | None = None,
    done_text: str | None = None,
) -> dict:
    calls = iter(results)

    async def poll(_name, _args):
        value = next(calls)
        if value == "INTERRUPT":
            raise KeyboardInterrupt
        if value == "FAILED":
            return CommandResult.error("E_POLL", "poll failed")
        if value == "TIMED_OUT":
            return CommandResult.timed_out("poll timed out")
        if value == "CANCELLED":
            return CommandResult.cancelled("poll cancelled")
        if value == "UNKNOWN":
            return CommandResult(CommandStatus.UNKNOWN, "delivery unknown")
        return CommandResult.ok(value)

    output = StringIO()
    policy = FollowPolicy(max_retries=max_retries)
    if interval_bounds is not None:
        policy.interval_bounds = tuple(interval_bounds)
    if done_text is not None:
        policy.is_done = lambda result: done_text in result.text
    with patch("asyncio.sleep", AsyncMock()) as sleep:
        code = await follow_loop(poll, "check", {}, interval, max_polls, policy, output)
    actual = json.loads(output.getvalue().splitlines()[-1])
    actual["exit"] = code
    if sleep.await_count:
        actual["effective_interval"] = sleep.await_args.args[0]
    return actual


def breaker(
    actions: list[str], threshold: int = 3, cooldown: float = 60, elapsed: float = 0
) -> dict:
    now = 100.0
    breaker = CircuitBreaker(threshold, cooldown, clock=lambda: now)
    transitions = {
        "allow_request": breaker.allow_request,
        "record_failure": breaker.record_failure,
        "record_success": breaker.record_success,
        "reset": breaker.reset,
    }
    result = None
    for action in actions:
        result = transitions[action]()
        if action == "record_failure":
            now += elapsed
    return {"result": result, "state": breaker.get_status().lower(), "failures": breaker.failures}


def make_connection(response: str | None):
    reader = Mock()
    if response is None:
        reader.readexactly = AsyncMock(side_effect=ConnectionResetError("connection dropped"))
    else:
        body = response.encode("utf-8")
        reader.readexactly = AsyncMock(side_effect=[struct.pack(">I", len(body)), body])
    writer = Mock()
    writer.drain = AsyncMock()
    writer.wait_closed = AsyncMock()
    writer.transport.get_extra_info.return_value = None
    return reader, writer


async def tcp(connections: list[str | None], actions: list[str]) -> dict:
    open_connection = AsyncMock(
        side_effect=[make_connection(response) for response in connections]
    )
    sessions = []
    actual = {}
    active_during = []
    async with AsyncExitStack() as cleanup:
        with patch("asyncio.open_connection", open_connection):
            for action in actions:
                if action == "enter":
                    session = TcpSession("127.0.0.1", 9600)
                    lifetime = AsyncExitStack()
                    await lifetime.enter_async_context(session)
                    cleanup.push_async_callback(lifetime.aclose)
                    sessions.append((session, lifetime))
                    active_during.append(get_active_session() is session)
                elif action == "exit":
                    _, lifetime = sessions.pop()
                    await lifetime.aclose()
                elif action == "call":
                    try:
                        actual["response"] = (await sessions[-1][0].call(b"payload")).decode(
                            "utf-8"
                        )
                    except ConnectionError:
                        actual["error"] = "ConnectionError"
                else:
                    raise ValueError(f"unknown session action {action!r}")
            active = get_active_session()
            actual["active"] = (
                None
                if active is None
                else "session"
                if sessions and active is sessions[-1][0]
                else "unexpected session"
            )
            actual["active_during"] = active_during
            actual["connections"] = open_connection.call_count
    return actual


def run_follow(given: dict) -> dict:
    return asyncio.run(follow(**given))


def run_tcp(given: dict) -> dict:
    return asyncio.run(tcp(**given))
