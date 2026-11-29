"""Cache hints for MCP CacheableResult support."""

from __future__ import annotations

import hashlib
from typing import Literal, TypedDict


class CacheHint(TypedDict, total=False):
    """Embed in CommandResult.data to signal caching at MCP layer."""
    ttl_ms: int
    cache_scope: Literal["global", "session", "request"]


class ETagStore:
    """Stores ETags for tool call results, keyed by name+args."""

    def __init__(self, maxsize: int = 256) -> None:
        self._store: dict[str, str] = {}
        self._maxsize = maxsize

    def compute(self, name: str, args: str, text: str) -> str:
        key = f"{name}:{args}:{text}"
        etag = hashlib.sha1(key.encode()).hexdigest()[:16]  # noqa: S324
        store_key = f"{name}:{args}"
        if len(self._store) >= self._maxsize:
            oldest = next(iter(self._store))
            del self._store[oldest]
        self._store[store_key] = etag
        return etag

    def get(self, name: str, args: str) -> str | None:
        return self._store.get(f"{name}:{args}")
