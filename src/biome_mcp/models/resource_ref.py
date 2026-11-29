"""ResourceRef — engine-agnostic resource link."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ResourceRef:  # dsl/models/resource-ref.data-contract
    """Lightweight resource reference, converted to MCP ResourceLink at boundary."""

    uri: str
    name: str = ""
    mime_type: str = ""
