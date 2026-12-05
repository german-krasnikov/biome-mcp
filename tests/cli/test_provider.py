"""S32-S37: MCPToolProvider hooks, CB, metrics, lazy init."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastmcp.tools import ToolResult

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
    from mcp_types import ToolAnnotations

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
