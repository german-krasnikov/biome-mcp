"""S32-S37: MCPToolProvider hooks, CB, metrics, lazy init."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastmcp.tools import ToolResult
from mcp_types import InputRequiredResult, ListRootsRequest, ToolAnnotations

from biome_mcp.circuit_breaker import CircuitBreaker
from biome_mcp.hooks import POST_HOOKS
from biome_mcp.metrics import MetricsCollector


def make_fake_mcp(tool_result: str = "ok result") -> MagicMock:
    """Minimal CompactMCP-like mock."""
    tool = MagicMock()
    tool.description = "Test tool"
    tool.parameters = {"properties": {}, "required": []}
    # No real annotations — use a plain object to avoid MagicMock truthy traps
    tool.annotations = None

    tool.name = "test_tool"

    mcp = MagicMock()
    mcp.list_tools = AsyncMock(return_value=[tool])
    mcp.get_tool = AsyncMock(return_value=tool)
    mcp.call_tool = AsyncMock(return_value=ToolResult(content=tool_result))
    return mcp


def test_s36_list_tools_cached() -> None:
    """S36: list_tools() cached — second call returns same object."""
    from biome_mcp.cli.provider import MCPToolProvider

    mcp = make_fake_mcp()
    p = MCPToolProvider(mcp)

    tools1 = p.list_tools()
    tools2 = p.list_tools()
    assert tools1 is tools2


def test_s37_call_never_calls_list_tools() -> None:
    """S37: call_tool_sync never calls list_tools()."""
    from biome_mcp.cli.provider import MCPToolProvider

    mcp = make_fake_mcp("pong")
    p = MCPToolProvider(mcp)

    list_calls: list[int] = []
    original_list = p.list_tools.__func__  # type: ignore[attr-defined]

    def patched_list() -> list:
        list_calls.append(1)
        return original_list(p)

    p.list_tools = patched_list  # type: ignore[method-assign]

    p.call_tool_sync("test_tool", {})
    assert list_calls == []


def test_s32_hooks_called_after_call() -> None:
    """S32: call_tool_sync calls run_post_hooks."""
    from biome_mcp.cli.provider import MCPToolProvider

    hook_calls: list[tuple[str, str]] = []

    async def my_hook(cmd: str, args: dict, result: str, mw: object) -> str:
        hook_calls.append((cmd, result))
        return result

    POST_HOOKS.setdefault("test_tool", []).append(my_hook)
    try:
        mcp = make_fake_mcp("hook result")
        p = MCPToolProvider(mcp)
        p.call_tool_sync("test_tool", {})
        assert len(hook_calls) == 1
        assert hook_calls[0][0] == "test_tool"
    finally:
        POST_HOOKS.get("test_tool", []).remove(my_hook)


def test_s33_cb_open_fast_fail() -> None:
    """S33: CB OPEN → returns error without calling mcp.call_tool."""
    from biome_mcp.cli.provider import MCPToolProvider

    mcp = make_fake_mcp()
    cb = CircuitBreaker(threshold=1)
    cb.record_failure()  # one failure at threshold=1 → OPEN

    p = MCPToolProvider(mcp, circuit_breaker=cb)
    result = p.call_tool_sync("test_tool", {})

    assert result.error_code is not None or result.status.value == "failed"
    mcp.call_tool.assert_not_called()


def test_s34_cb_records_success() -> None:
    """S34: CB records success after successful call."""
    from biome_mcp.cli.provider import MCPToolProvider

    mcp = make_fake_mcp("ok")
    cb = CircuitBreaker()

    p = MCPToolProvider(mcp, circuit_breaker=cb)
    p.call_tool_sync("test_tool", {})

    assert cb.state == CircuitBreaker.CLOSED
    assert cb.failures == 0


def test_s35_metrics_timer_records() -> None:
    """S35: call_tool_sync records to metrics timer observations."""
    from biome_mcp.cli.provider import MCPToolProvider

    mcp = make_fake_mcp("val")
    collector = MetricsCollector()

    p = MCPToolProvider(mcp, metrics=collector)
    p.call_tool_sync("test_tool", {})

    assert "cli.test_tool" in collector._observations

def test_native_fastmcp_cli_preserves_text_effect_and_call_errors():
    from fastmcp import FastMCP

    from biome_mcp.cli.provider import MCPToolProvider

    server = FastMCP("readback")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True), output_schema=None)
    def inspect_item(value: str) -> str:
        return value

    provider = MCPToolProvider(server)
    assert provider.list_tools() == [provider.get_tool("inspect_item")]
    assert provider.get_tool("inspect_item")["effect"] == "read"
    assert provider.call_tool_sync("inspect_item", {"value": "ok"}).text == "ok"
    assert provider.call_tool_sync("inspect_item", {}).error_code is not None


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_code"),
    [
        (TimeoutError("deadline"), "timed_out", None),
        (ConnectionResetError("lost"), "failed", "connection_lost"),
    ],
)
async def test_async_provider_preserves_transport_failure_category(
    exception, expected_status, expected_code,
):
    from biome_mcp.cli.provider import MCPToolProvider

    mcp = make_fake_mcp()
    mcp.call_tool.side_effect = exception

    result = await MCPToolProvider(mcp).call_tool_async("test_tool", {})

    assert result.status == expected_status
    assert result.error_code == expected_code
    assert result.text == str(exception)


@pytest.fixture
def input_required_tool():
    from fastmcp import FastMCP

    from biome_mcp.cli.provider import MCPToolProvider

    server = FastMCP("interactive")
    calls = []

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def inspect_roots() -> str | InputRequiredResult:
        calls.append("inspect_roots")
        return InputRequiredResult(
            input_requests={
                "roots-42": ListRootsRequest(
                    method="roots/list",
                    params={"_meta": {"private": "nested-secret"}},
                ),
            },
            request_state="raw-server-secret",
            _meta={"private": "top-level-secret"},
        )

    @server.tool
    def fact() -> str:
        calls.append("fact")
        return "observed"

    expected = {
        "resultType": "input_required",
        "inputRequests": {"roots-42": {"method": "roots/list"}},
    }
    return MCPToolProvider(server), calls, expected


def test_native_pending_input_is_a_typed_cli_provider_result(input_required_tool):
    provider, calls, expected = input_required_tool

    result = provider.call_tool_sync("inspect_roots", {})

    assert result.status == "pending_input"
    assert result.data == expected
    display = json.loads(result.text)
    assert display.pop("hint") == "Continuation is not supported by this CLI. Use an MCP client."
    assert display == expected
    assert calls == ["inspect_roots"]


@pytest.mark.parametrize(
    ("argv", "expected_calls"),
    [
        (["call", "inspect_roots"], ["inspect_roots"]),
        (["batch", "inspect_roots\nfact"], ["inspect_roots", "fact"]),
        (["call", "inspect_roots", "--follow", "0s", "--max-polls", "3"], ["inspect_roots"]),
    ],
)
def test_native_pending_input_survives_cli_routes_without_replay(
    input_required_tool, argv, expected_calls, capsys,
):
    from biome_mcp.cli.app import BiomeCLI

    provider, calls, expected = input_required_tool

    code = BiomeCLI(provider).dispatch_one(argv)

    assert code == 1
    assert calls == expected_calls
    captured = capsys.readouterr()
    private = ("raw-server-secret", "top-level-secret", "nested-secret", "requestState", "_meta")
    for secret in private:
        assert secret not in captured.out
        assert secret not in captured.err
    first, *rest = captured.out.splitlines()
    if argv[0] == "batch":
        first = first.removeprefix("inspect_roots: ")
        assert rest == ["fact: observed"]
    if "--follow" in argv:
        event = json.loads(first)
        assert event["status"] == "pending_input"
        assert not event.get("retry")
        assert not event.get("complete")
        first = event["text"]
    display = json.loads(first)
    assert display.pop("hint") == "Continuation is not supported by this CLI. Use an MCP client."
    assert display == expected
