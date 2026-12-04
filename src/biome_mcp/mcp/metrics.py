"""Measure tool requests using the native FastMCP dispatch hooks."""

from __future__ import annotations

from asyncio import CancelledError
from contextlib import contextmanager
from contextvars import ContextVar

from fastmcp.server.middleware import Middleware

from biome_mcp.mcp.agent_surface import AGENT_TOOLS, AgentMCP
from biome_mcp.metrics import MetricsCollector


class ToolMetrics(Middleware):
    """Collect counts and latency without storing tool arguments or results."""

    def __init__(self, collector: MetricsCollector) -> None:
        self.collector = collector
        self._calling_tool = ContextVar("biome_metrics_calling_tool", default=False)

    @contextmanager
    def _request(self, method: str):
        key = f"mcp.{method}"
        self.collector.inc(f"{key}.requests")
        with self.collector.timer(f"{key}.duration_ms"):
            try:
                yield
            except CancelledError:
                self.collector.inc(f"{key}.cancelled")
                raise
            except Exception:
                self.collector.inc(f"{key}.errors")
                raise

    async def on_call_tool(self, context, call_next):
        if self._calling_tool.get():
            return await call_next(context)
        token = self._calling_tool.set(True)
        try:
            with self._request("tools/call"):
                result = await call_next(context)
                if result.is_error:
                    self.collector.inc("mcp.tools/call.errors")
                return result
        finally:
            self._calling_tool.reset(token)

    async def on_list_tools(self, context, call_next):
        # Discovery can consult the authorized catalog inside a tools/call.
        if self._calling_tool.get():
            return await call_next(context)
        with self._request("tools/list"):
            tools = await call_next(context)
            server = context.fastmcp_context.fastmcp
            # AgentMCP projects the authorized list after response caching.
            count = (
                sum(tool.name in AGENT_TOOLS for tool in tools)
                if isinstance(server, AgentMCP) and server.compact else len(tools)
            )
            self.collector.observe("mcp.tools/list.count", count)
            return tools
