"""The MCP facade exposes the native FastMCP types."""

from __future__ import annotations


def test_tool_error_reexported():
    from fastmcp.exceptions import ToolError as NativeToolError

    from biome_mcp.mcp import ToolError

    assert ToolError is NativeToolError


def test_context_reexported():
    from fastmcp import Context as NativeContext

    from biome_mcp.mcp import Context

    assert Context is NativeContext
