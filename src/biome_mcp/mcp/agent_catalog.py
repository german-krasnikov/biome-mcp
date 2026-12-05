"""Model-visible engine descriptors for the compact discovery tools."""

from collections.abc import Sequence
from typing import Any

from fastmcp import Context
from fastmcp.exceptions import ToolError
from fastmcp.server.transforms.catalog import CatalogTransform
from fastmcp.tools import Tool
from fastmcp.utilities.json_schema import is_object_schema
from mcp_types import ListToolsResult
from mcp_types.methods import serialize_server_result
from mcp_types.version import LATEST_PROTOCOL_VERSION, MODERN_PROTOCOL_VERSIONS

AGENT_TOOLS = frozenset({"discover_tools", "tool_help", "read_game_tool", "edit_game_tool"})


class AgentCatalog(CatalogTransform):
    async def transform_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [tool for tool in tools if tool.name in AGENT_TOOLS]

    async def descriptor(self, name: str, ctx: Context) -> dict[str, Any]:
        for tool in await self.get_tool_catalog(ctx):
            if tool.name == name:
                request = ctx.request_context
                version = request.protocol_version if request else LATEST_PROTOCOL_VERSION
                schema = tool.output_schema
                if version not in MODERN_PROTOCOL_VERSIONS and schema is not None:
                    schema = _legacy_output_schema(schema)
                listing = ListToolsResult(tools=[tool.to_mcp_tool(outputSchema=schema)])
                data = listing.model_dump(mode="json", by_alias=True, exclude_none=True)
                return serialize_server_result("tools/list", version, data)["tools"][0]
        raise ToolError(f"Unknown tool {name}")


def _legacy_output_schema(schema: dict[str, Any]) -> dict[str, Any]:
    # FastMCP 4.2.6 applies this wire conversion only in its tools/list handler.
    # Legacy clients receive non-object values inside a typed result envelope.
    if is_object_schema(schema):
        return {**schema, "type": "object"}
    return {
        "type": "object",
        "properties": {"result": schema},
        "required": ["result"],
        "x-fastmcp-wrap-result": True,
        **{key: schema[key] for key in ("$defs", "definitions") if key in schema},
    }


def schema_type(property_schema: dict[str, Any], schema: dict[str, Any]) -> str:
    """Summarize common JSON Schema types without copying the complete descriptor."""
    return _schema_type(property_schema, schema, frozenset())


def _schema_type(
    part: dict[str, Any], schema: dict[str, Any], seen: frozenset[str]
) -> str:
    if not isinstance(part, dict):
        return "any"
    kind = part.get("type")
    if isinstance(kind, str):
        return kind
    if isinstance(kind, list):
        return "|".join(kind)
    if alternatives := part.get("anyOf") or part.get("oneOf"):
        types = (_schema_type(option, schema, seen) for option in alternatives)
        return "|".join(dict.fromkeys(types))
    ref = part.get("$ref", "")
    if ref.startswith("#/") and ref not in seen:
        target = schema
        for token in ref[2:].split("/"):
            target = target.get(token.replace("~1", "/").replace("~0", "~"), {})
            if not isinstance(target, dict):
                return "any"
        return _schema_type(target, schema, seen | {ref})
    return "any"
