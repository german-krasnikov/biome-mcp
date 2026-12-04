"""Multi-mode FastMCP server runner."""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP


async def run_server(
    mcp: FastMCP,
    mode: Literal["stdio", "http", "sse"] = "stdio",
    **kwargs: Any,
) -> None:
    """Run a FastMCP server with its transport options."""
    if mode not in {"stdio", "http", "sse"}:
        raise ValueError(f"unknown server mode: {mode}")
    await mcp.run_async(transport=mode, **kwargs)
