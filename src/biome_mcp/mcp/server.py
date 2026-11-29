"""Multi-mode MCP server runner."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer


async def run_server(
    mcp: MCPServer,
    mode: Literal["stdio", "http", "sse"] = "stdio",
    **kwargs: Any,
) -> None:
    """Run an MCPServer in the specified transport mode."""
    if mode == "stdio":
        await mcp.run_stdio_async()
    elif mode == "http":
        await mcp.run_streamable_http_async(**kwargs)
    elif mode == "sse":
        await mcp.run_sse_async(**kwargs)
    else:
        msg = f"unknown server mode: {mode}"
        raise ValueError(msg)
