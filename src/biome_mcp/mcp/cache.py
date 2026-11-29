"""Cache hints for MCP CacheableResult support."""

from __future__ import annotations

from typing import Literal, TypedDict


class CacheHint(TypedDict, total=False):
    """Embed in CommandResult.data to signal caching at MCP layer."""
    ttl_ms: int
    cache_scope: Literal["global", "session", "request"]
