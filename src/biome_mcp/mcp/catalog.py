"""Compact tool catalog generator for CompactMCP."""

# DSL: see dsl/models/tool-info.data-contract

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer


def generate_catalog(mcp: MCPServer) -> str:
    """Generate compact tool catalog grouped by namespace prefix.

    Groups tools by the prefix before the first underscore.
    Format: "namespace: tool1(p1,p2), tool2(p1) | other: ..."
    """
    groups: dict[str, list[str]] = defaultdict(list)
    for tool_name, tool in sorted(mcp._tool_manager._tools.items()):
        ns = tool_name.split("_")[0] if "_" in tool_name else tool_name
        params = ",".join(tool.parameters.get("properties", {}).keys())
        groups[ns].append(f"{tool_name}({params})")
    return " | ".join(f"{ns}: {', '.join(tools)}" for ns, tools in groups.items())
