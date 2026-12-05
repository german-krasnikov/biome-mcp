"""Tests for --follow routing in handlers.py (F22-F26)."""
from __future__ import annotations

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from typing import Any

import pytest
from fastmcp import FastMCP
from mcp_types import ToolAnnotations

from biome_mcp.cli.follow_policy import FollowPolicy
from biome_mcp.cli.handlers import make_call_handler
from biome_mcp.cli.provider import MCPToolProvider
from biome_mcp.errors import BiomeError, ErrorCode
from biome_mcp.models.result import CommandResult


class FakeToolProvider:
    def __init__(self, results=None):
        self._results = results or {}

    def list_tools(self) -> list:
        return []

    def get_tool(self, name: str):
        if name in self._results:
            return {"name": name, "description": "", "input_schema": {}, "effect": "read"}
        return None

    def call_tool_sync(self, name: str, args: dict) -> CommandResult:
        if name not in self._results:
            raise BiomeError(ErrorCode.COMMAND_NOT_FOUND, f"tool '{name}' not found")
        return self._results[name]


class FakeAsyncProvider(FakeToolProvider):
    """FakeToolProvider with call_tool_async for --follow tests."""

    async def call_tool_async(self, name: str, args: dict[str, Any]) -> CommandResult:
        return CommandResult.ok('{"status": "done"}')


def _run(handler, argv: list[str]) -> tuple[str, str, int]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = handler(argv)
    return out.getvalue(), err.getvalue(), code


def test_F22_no_async_support():
    provider = FakeToolProvider()  # no call_tool_async
    handler = make_call_handler(provider)
    out, err, code = _run(handler, ["--follow", "1s", "scene_inspect"])
    assert code == 1
    assert "does not support" in err


def test_F23_bad_interval():
    provider = FakeAsyncProvider()
    handler = make_call_handler(provider)
    out, err, code = _run(handler, ["--follow", "bad-interval", "scene_inspect"])
    assert code == 3
    assert "--follow" in err


def test_F24_no_tool_name():
    provider = FakeAsyncProvider()
    handler = make_call_handler(provider)
    out, err, code = _run(handler, ["--follow", "1s"])
    assert code == 3
    assert "tool name" in err


def test_F25_no_follow_regression():
    provider = FakeToolProvider(results={"scene_inspect": CommandResult.ok("ok result")})
    handler = make_call_handler(provider)
    out, err, code = _run(handler, ["scene_inspect"])
    assert code == 0
    assert "ok result" in out


def test_F26_working_follow():
    provider = FakeAsyncProvider(results={"scene_inspect": CommandResult.ok("ok")})
    handler = make_call_handler(provider)
    out, err, code = _run(handler, ["--follow", "0s", "scene_inspect"])
    assert code == 0
    lines = [json.loads(x) for x in out.strip().splitlines() if x.strip()]
    assert len(lines) == 1
    assert lines[0].get("complete") is True


@pytest.mark.parametrize(
    ("tool", "flags", "expected_code", "diagnostic"),
    [
        ("mutate", [], 3, "read-only"),
        ("unclassified", [], 3, "read-only"),
        ("no_such_tool", [], 2, "not found"),
        ("observe", ["--dry-run"], 3, "--dry-run"),
        ("observe", ["--max-polls", "0"], 3, "--max-polls"),
        ("observe", ["--max-polls", "-1"], 3, "--max-polls"),
    ],
)
def test_follow_checks_routing_before_invoking(tool, flags, expected_code, diagnostic):
    calls = []
    mcp = FastMCP("read-only-polls")

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False))
    def mutate() -> str:
        calls.append("mutate")
        return '{"status":"done"}'

    @mcp.tool
    def unclassified() -> str:
        calls.append("unclassified")
        return '{"status":"done"}'

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def observe() -> str:
        calls.append("observe")
        return '{"status":"done"}'

    out, err, code = _run(
        make_call_handler(MCPToolProvider(mcp)), [tool, "--follow", "0s", *flags],
    )
    assert calls == []
    assert out == ""
    assert code == expected_code
    assert diagnostic in err


def test_follow_polls_real_annotated_read():
    mcp = FastMCP("read-only-polls")
    states = iter(["running", "done"])

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def get_test_run(run_id: str) -> str:
        return json.dumps({"run_id": run_id, "status": next(states)})

    out, err, code = _run(
        make_call_handler(MCPToolProvider(mcp)),
        ["get_test_run", "run_id=run-42", "--follow", "0s", "--max-polls", "2"],
    )
    lines = [json.loads(line) for line in out.splitlines()]
    assert (err, code) == ("", 0)
    assert [json.loads(line["text"]) for line in lines] == [
        {"run_id": "run-42", "status": "running"},
        {"run_id": "run-42", "status": "done"},
    ]


def test_follow_does_not_retry_native_validation_failure():
    mcp = FastMCP("read-only-polls")

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    def observe(count: int) -> str:
        return str(count)

    out, _, code = _run(
        make_call_handler(MCPToolProvider(mcp), follow=FollowPolicy(max_retries=5)),
        ["observe", "count=not-an-int", "--follow", "0s", "--max-polls", "3"],
    )
    lines = [json.loads(line) for line in out.splitlines()]
    assert code == 3
    assert len(lines) == 1
    assert lines[0]["status"] == "invalid_args"
