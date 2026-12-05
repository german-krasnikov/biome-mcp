"""FastMCP composition with compact schemas and conditional text results."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_context
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import FunctionTool, Tool, ToolResult
from fastmcp.utilities.versions import VersionSpec
from mcp_types import TextContent, ToolAnnotations

from biome_mcp.mcp.protocol_errors import ToolLookupErrors
from biome_mcp.models.descriptor import CommandDescriptor, CommandEffect

SchemaHook = Callable[[str, dict[str, Any]], None]


def strip_titles(tool_name: str, schema: dict[str, Any]) -> None:
    """Remove 'title' from every property and the schema root."""
    schema.pop("title", None)
    for pdef in schema.get("properties", {}).values():
        pdef.pop("title", None)


def forbid_extra_properties(tool_name: str, schema: dict[str, Any]) -> None:
    """Set additionalProperties: false if properties are present."""
    if schema.get("properties"):
        schema.setdefault("additionalProperties", False)


def inject_descriptions(
    by_tool: Mapping[str, Mapping[str, str]],
    common: Mapping[str, str] | None = None,
) -> SchemaHook:
    """Return a hook that injects param descriptions from lookup tables."""
    _common = common or {}

    def hook(tool_name: str, schema: dict[str, Any]) -> None:
        tool_descs = by_tool.get(tool_name, {})
        for pname, pdef in schema.get("properties", {}).items():
            if "description" not in pdef:
                desc = tool_descs.get(pname) or _common.get(pname)
                if desc:
                    pdef["description"] = desc

    return hook


def truncate_descriptions(max_chars: int = 80) -> SchemaHook:
    """Return a hook that truncates property descriptions exceeding max_chars."""
    def hook(tool_name: str, schema: dict[str, Any]) -> None:
        for pdef in schema.get("properties", {}).values():
            desc = pdef.get("description", "")
            if len(desc) > max_chars:
                pdef["description"] = desc[:max_chars - 1] + "…"
    return hook


def inject_extras(
    by_tool: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> SchemaHook:
    """Return a hook that merges extra schema keys (e.g. pattern) into params."""
    def hook(tool_name: str, schema: dict[str, Any]) -> None:
        tool_extras = by_tool.get(tool_name, {})
        for pname, pdef in schema.get("properties", {}).items():
            for k, v in tool_extras.get(pname, {}).items():
                pdef.setdefault(k, v)

    return hook


class _ToolSchemas(Transform):
    def __init__(self, hooks: Sequence[SchemaHook], *, auto_title: bool = False) -> None:
        self.hooks = tuple(hooks)
        self.auto_title = auto_title

    def _apply(self, tool: Tool) -> Tool:
        updates: dict[str, Any] = {}
        if self.hooks:
            schema = deepcopy(tool.parameters)
            for hook in self.hooks:
                hook(tool.name, schema)
            updates["parameters"] = schema
        if self.auto_title and not tool.title:
            updates["title"] = tool.name.replace("_", " ").title()
        return tool.model_copy(update=updates) if updates else tool

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [self._apply(tool) for tool in tools]

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None,
    ) -> Tool | None:
        tool = await call_next(name, version=version)
        return self._apply(tool) if tool is not None else None


def apply_schema_hooks(mcp: FastMCP, hooks: Sequence[SchemaHook]) -> None:
    """Apply schema hooks to the server's tool catalog and lookups."""
    mcp.add_transform(_ToolSchemas(hooks))


def descriptor_to_annotations(d: CommandDescriptor) -> ToolAnnotations:
    """Map CommandDescriptor effect/blast_radius to MCP ToolAnnotations."""
    read_only = d.effect == CommandEffect.READ
    destructive = not read_only and d.blast_radius > 0
    idempotent = d.effect == CommandEffect.IDEMPOTENT_WRITE
    open_world = d.blast_radius > 1
    return ToolAnnotations(
        read_only_hint=read_only,
        destructive_hint=destructive,
        idempotent_hint=idempotent,
        open_world_hint=open_world,
    )


class CompactMCP(FastMCP):
    """FastMCP server with schema hooks and conditional text results."""

    def __init__(
        self,
        name: str,
        *,
        schema_hooks: Sequence[SchemaHook] = (),
        reject_unknown_args: bool = False,
        etag_cache: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(name, **kwargs)
        self.add_middleware(ToolLookupErrors())
        self.add_transform(_ToolSchemas(schema_hooks, auto_title=True))
        self._reject_unknown_args = reject_unknown_args
        self._etag_cache = etag_cache

    async def list_registered_tools(self) -> Sequence[Tool]:
        """List the full callable catalog for direct consumers."""
        return await super().list_tools(run_middleware=False)

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        version: VersionSpec | None = None,
        run_middleware: bool = True,
    ) -> ToolResult:
        # FastMCP dispatches here again inside its middleware chain.
        if run_middleware or (not arguments and not self._etag_cache):
            return await super().call_tool(
                name, arguments, version=version, run_middleware=run_middleware,
            )

        arguments = arguments or {}
        tool = await self.get_tool(name, version=version)
        validated_arguments = arguments
        if tool is not None and tool.parameters.get("additionalProperties") is False:
            properties = tool.parameters.get("properties", {})
            unknown = set(arguments) - properties.keys()
            if unknown and self._reject_unknown_args:
                joined = ", ".join(sorted(unknown))
                raise ToolError(f"unknown argument(s) for tool {name}: {joined}")
            if unknown and isinstance(tool, FunctionTool):
                validated_arguments = {
                    key: value for key, value in arguments.items() if key in properties
                }

        result = await super().call_tool(
            name, validated_arguments, version=version, run_middleware=False,
        )
        if (
            not self._etag_cache or result.is_error
            or tool is None or tool.annotations is None or not tool.annotations.read_only_hint
            or tool.output_schema is not None or result.structured_content is not None
            or len(result.content) != 1 or not isinstance(result.content[0], TextContent)
        ):
            return result

        content = result.content[0]
        representation = json.dumps(
            [name, arguments, content.model_dump(mode="json", by_alias=True), result.meta],
            sort_keys=True, separators=(",", ":"), default=str,
        )
        tag = hashlib.sha256(representation.encode()).hexdigest()[:16]
        meta = {**(result.meta or {}), "dev.biome/etag": tag}
        try:
            request = get_context().request_context
        except RuntimeError:
            request = None
        if request and request.meta and request.meta.get("dev.biome/ifNoneMatch") == tag:
            content = content.model_copy(update={"text": f"not_modified etag={tag}"})
        return result.model_copy(update={"content": [content], "meta": meta})
