"""Preserve the negotiated legacy JSON-RPC error for unknown tool names."""

from fastmcp.exceptions import DisabledError, MCPError, NotFoundError
from fastmcp.server.middleware import Middleware
from mcp_types import INVALID_PARAMS

_LEGACY_VERSIONS = {"2025-11-25", "2025-06-18", "2025-03-26"}


class ToolLookupErrors(Middleware):
    async def on_call_tool(self, context, call_next):
        try:
            return await call_next(context)
        except (NotFoundError, DisabledError) as exc:
            request = context.fastmcp_context.request_context
            if request is None or request.protocol_version not in _LEGACY_VERSIONS:
                raise
            raise MCPError(INVALID_PARAMS, f"Unknown tool: {context.message.name!r}") from exc
