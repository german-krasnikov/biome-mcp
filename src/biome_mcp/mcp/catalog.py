"""Compact tool catalog generator for CompactMCP."""

# DSL: see dsl/models/tool-info.data-contract

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from biome_mcp.mcp.skills import BatchSkill

if TYPE_CHECKING:
    from biome_mcp.mcp.compose import CompactMCP


async def generate_catalog(mcp: CompactMCP) -> str:
    """Generate compact tool catalog grouped by namespace prefix.

    Groups tools by the prefix before the first underscore.
    Format: "namespace: tool1(p1,p2), tool2(p1) | other: ..."
    """
    groups: dict[str, list[str]] = defaultdict(list)
    for tool in sorted(await mcp.list_registered_tools(), key=lambda item: item.name):
        tool_name = tool.name
        ns = tool_name.split("_")[0] if "_" in tool_name else tool_name
        params = ",".join(tool.parameters.get("properties", {}).keys())
        groups[ns].append(f"{tool_name}({params})")
    return " | ".join(f"{ns}: {', '.join(tools)}" for ns, tools in groups.items())


async def generate_system_prompt(
    mcp: CompactMCP,
    *,
    namespace_help: dict[str, str] | None = None,
    max_catalog_chars: int = 800,
    batch: BatchSkill | None = None,
) -> str:
    """Render a catalog and any guides the caller explicitly selected."""
    catalog = await generate_catalog(mcp)
    if len(catalog) > max_catalog_chars:
        catalog = catalog[:max_catalog_chars]

    parts = [f"# Tools\n{catalog}"]
    if batch is not None:
        parts.append(batch.instructions)

    if namespace_help:
        ns_lines = "\n".join(f"{ns}: {help_}" for ns, help_ in namespace_help.items())
        parts.append(f"# Namespaces\n{ns_lines}")

    return "\n\n".join(parts)
