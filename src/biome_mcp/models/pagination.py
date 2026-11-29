"""Cursor-based pagination primitives. Engine-agnostic, no MCP imports."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class PageSpec:  # dsl/models/page-spec.data-contract
    limit: int = 50
    cursor: str | None = None   # opaque: base64(offset_int)

    def __post_init__(self) -> None:
        if self.limit <= 0:
            raise ValueError(f"limit must be > 0, got {self.limit}")

    def offset(self) -> int:
        """Decode cursor to integer offset; 0 if None."""
        if self.cursor is None:
            return 0
        try:
            return int(base64.urlsafe_b64decode(self.cursor.encode()).decode())
        except Exception as exc:
            raise ValueError("invalid cursor") from exc

    @staticmethod
    def encode(offset: int) -> str:
        """Encode offset as opaque cursor string."""
        return base64.urlsafe_b64encode(str(offset).encode()).decode()


@dataclass(frozen=True, slots=True)
class PageResult:  # dsl/models/page-result.data-contract
    items: tuple[Any, ...]
    total: int | None     # None = unknown
    next_cursor: str | None   # None = last page
    has_more: bool

    @classmethod
    def from_slice(
        cls, items: list[Any], offset: int, limit: int, total: int
    ) -> PageResult:
        """Build a PageResult from a full list slice."""
        page = items[offset : offset + limit]
        has_more = offset + limit < total
        next_cursor = PageSpec.encode(offset + limit) if has_more else None
        return cls(
            items=tuple(page),
            total=total,
            next_cursor=next_cursor,
            has_more=has_more,
        )
