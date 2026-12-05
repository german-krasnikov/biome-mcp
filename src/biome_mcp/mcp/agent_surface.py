"""Small agent-facing catalog with typed dispatch to the complete engine API."""

from __future__ import annotations

import json
from collections.abc import Sequence
from contextvars import ContextVar
from typing import Any, Literal

from fastmcp import Context
from fastmcp.exceptions import ToolError
from fastmcp.tools import Tool, ToolResult
from mcp_types import TextContent, ToolAnnotations
from pydantic import JsonValue

from biome_mcp.mcp.agent_catalog import AGENT_TOOLS as AGENT_TOOLS
from biome_mcp.mcp.agent_catalog import AgentCatalog
from biome_mcp.mcp.cache import ETagStore
from biome_mcp.mcp.compose import CompactMCP

Output = Literal["text", "json"]


def json_line(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _text(value: str) -> ToolResult:
    return ToolResult(content=value)


def _cell(value: Any) -> str:
    if isinstance(value, str):
        return json_line(value)[1:-1]
    return json_line(value)


_TREE_TOOLS = frozenset({"get_scene_tree", "get_world_tree"})
_TEXT_BYTE_LIMIT = 16000


def _tree_status(limits: dict, inline_pages: bool = False, child_arg: str = "") -> str:
    reasons = ", ".join(limits["reasons"])
    root_ids = limits["resume_roots"]
    roots = ", ".join(json_line(root) for root in root_ids[:4])
    if len(root_ids) > 4:
        roots += " (more in JSON)"
    root_id = json_line(limits["root_id"])
    if limits.get("resume_roots_truncated"):
        roots += " (partial list)"
    options = f"root_id={root_id}, depth={limits['depth']}, max_nodes={limits['max_nodes']}"
    next_read = ""
    if "depth" in limits["reasons"]:
        next_read += ". Increase depth to expand that branch"
    if "max_nodes" in limits["reasons"] or limits.get("resume_roots_truncated"):
        if inline_pages:
            next_read += ". Page siblings with children_only=true and a bounded max_nodes"
        elif child_arg:
            next_read += f". Page siblings with get_node_children({child_arg}=ID, page_size=50)"
    status = (
        f"… tree incomplete ({reasons}) for {options}. Continue with root_id={roots}{next_read}"
    )
    if len(status.encode()) > _TEXT_BYTE_LIMIT // 2:
        return f"… tree incomplete ({reasons}). Request JSON for continuation IDs."
    return status


def _add_tree_defaults(
    arguments: dict, supported: dict[str, Any], limit: int, *, projected: bool = False
) -> None:
    if not projected:
        if "format" in supported:
            arguments.setdefault("format", "text")
        if "max_nodes" in supported:
            arguments.setdefault("max_nodes", limit)
    if arguments.get("format") == "text" and "include_ids" in supported:
        arguments.setdefault("include_ids", True)


def compact_text(value: Any, limit: int) -> str:
    """Common row keys appear once. String leaves retain their line boundaries."""
    if isinstance(value, dict):
        if isinstance(value.get("text"), str) and value.get("format") in {"text", "summary"}:
            limits = value.get("tree_limits")
            return f"{_tree_status(limits)}\n{value['text']}" if limits else value["text"]
        if len(value) == 1:
            inner = next(iter(value.values()))
            if isinstance(inner, (str, list)):
                return compact_text(inner, limit)
        return "\n".join(f"{key}: {compact_text(item, limit)}" for key, item in value.items())
    if isinstance(value, list):
        rows = value[:limit]
        if rows and all(
            isinstance(row, dict) and isinstance(row.get("text"), str) for row in rows
        ):
            lines = [row["text"] for row in rows]
        elif (
            rows
            and isinstance(rows[0], dict)
            and all(isinstance(row, dict) and row.keys() == rows[0].keys() for row in rows)
        ):
            keys = list(rows[0])
            lines = [
                "\t".join(keys),
                *("\t".join(_cell(row[key]) for key in keys) for row in rows),
            ]
        else:
            lines = [_cell(row) for row in rows]
        if len(rows) < len(value):
            lines.append(f"… {len(value) - len(rows)} more rows")
        return "\n".join(lines) or "[]"
    return value if isinstance(value, str) else json_line(value)


class AgentMCP(CompactMCP):
    """Advertise four entry points; retain typed engine tools for direct callers."""

    def __init__(self, *args, catalog: dict, compact: bool, **kwargs):
        super().__init__(*args, **kwargs)
        self.catalog = catalog
        self.compact = compact
        self._agent_catalog = AgentCatalog()
        self._listing = ContextVar("agent_catalog_listing", default=False)
        self.etags = ETagStore()

    async def list_tools(self, *, run_middleware: bool = True) -> Sequence[Tool]:
        if not self.compact or (not run_middleware and self._listing.get()):
            return await super().list_tools(run_middleware=run_middleware)
        # FastMCP re-enters this method inside its listing middleware. Keep one
        # authorized catalog in that chain (including any response cache), then
        # project the result for this caller.
        token = self._listing.set(True)
        try:
            tools = await super().list_tools(run_middleware=run_middleware)
        finally:
            self._listing.reset(token)
        return await self._agent_catalog.list_tools(tools)

    async def visible_engine_tools(self, ctx: Context) -> Sequence[Tool]:
        """Return the engine tools the current MCP caller can discover."""
        tools = await self._agent_catalog.get_tool_catalog(ctx)
        return [tool for tool in tools if tool.name in self.catalog]

    def discover(
        self,
        query: str = "",
        category: str = "",
        offset: int = 0,
        limit: int = 20,
        *,
        visible_tools: set[str] | None = None,
    ) -> str:
        if offset < 0 or not 1 <= limit <= 100:
            raise ToolError("Use offset >= 0 and limit 1..100")
        words = query.casefold().split()
        results = []
        for name, spec in sorted(self.catalog.items()):
            if visible_tools is not None and name not in visible_tools:
                continue
            if category and spec["category"].casefold() != category.casefold():
                continue
            haystack = f"{name} {spec['summary']} {spec['category']}".casefold()
            if all(word in haystack for word in words):
                results.append(f"{name} {spec['effect']} {spec['category']}")
        rows = results[offset : offset + limit]
        if offset + len(rows) < len(results):
            rows.append(f"… {len(results)} matches; next offset {offset + limit}")
        return "\n".join(rows) or "No matches"

    def help_text(self, tool: str) -> str:
        if tool not in self.catalog:
            raise ToolError(f"Unknown tool {tool}")
        spec = self.catalog[tool]
        args = []
        for key, value in spec["args"].items():
            default = f"={json_line(value['default'])}" if "default" in value else ""
            args.append(f"{key}:{value['type']}{default}")
        return f"{tool}({', '.join(args)}) [{spec['effect']}]\n{spec['summary']}"

    async def tool_arguments(self, name: str) -> dict[str, Any]:
        """Get the arguments exposed by the currently registered tool."""
        tool = await self.get_tool(name)
        return tool.parameters.get("properties", {}) if tool is not None else {}

    async def invoke(
        self,
        tool: str,
        args: dict,
        *,
        write: bool,
        output: Output = "text",
        fields: list[str] | None = None,
        limit: int = 50,
        etag: bool = False,
        if_none_match: str = "",
    ) -> ToolResult:
        spec = self.catalog.get(tool)
        if not spec:
            raise ToolError(f"Unknown engine tool {tool}")
        if (spec["effect"] != "RO") != write:
            raise ToolError(f"{tool} requires {'read_game_tool' if write else 'edit_game_tool'}")
        if write and (fields or etag or if_none_match):
            raise ToolError("Projection and conditional results apply only to read tools")
        if not 1 <= limit <= 1000:
            raise ToolError("limit must be 1..1000")
        arguments = dict(args)
        tree_args = await self.tool_arguments(tool) if tool in _TREE_TOOLS else {}
        if "format" in tree_args and (output == "json" or fields):
            arguments.setdefault("format", "json")
        if tool in _TREE_TOOLS and output == "text":
            _add_tree_defaults(arguments, tree_args, limit, projected=bool(fields))
        child_args = await self.tool_arguments(tool) if tool == "get_node_children" else {}
        child_list = "cursor" in child_args
        if child_list and output == "text" and "page_size" in child_args:
            arguments.setdefault("page_size", min(limit, 200))
        if (
            tool == "execute_batch"
            and output == "text"
            and isinstance(arguments.get("commands"), list)
        ):
            commands = []
            tree_capabilities: dict[str, dict[str, Any]] = {}
            for entry in arguments["commands"]:
                if isinstance(entry, dict):
                    name = entry.get("cmd")
                    step_args = entry.get("args", {})
                    if (
                        isinstance(name, str)
                        and name in _TREE_TOOLS
                        and isinstance(step_args, dict)
                    ):
                        if name not in tree_capabilities:
                            tree_capabilities[name] = await self.tool_arguments(name)
                        step_args = dict(step_args)
                        supported = tree_capabilities[name]
                        _add_tree_defaults(step_args, supported, limit)
                        if "include_ids" in supported:
                            step_args.setdefault("include_ids", True)
                        if step_args or "args" in entry:
                            entry = {**entry, "args": step_args}
                commands.append(entry)
            arguments["commands"] = commands
        result = await self.call_tool(tool, arguments)
        if (
            result.is_error
            or result.meta
            or any(
                not isinstance(item, TextContent) or item.annotations or item.meta
                for item in result.content
            )
        ):
            return result
        data = result.structured_content
        if data is None:
            return result
        limits = (
            data.get("tree_limits") if tool in _TREE_TOOLS and isinstance(data, dict) else None
        )
        inline_pages = "children_only" in tree_args
        paged_children = child_list or (inline_pages and arguments.get("children_only"))
        cursor = data.get("next_cursor") if paged_children and isinstance(data, dict) else None
        if fields:
            if not isinstance(data, dict):
                raise ToolError("Field selection requires an object result")
            missing = set(fields) - data.keys()
            if missing:
                raise ToolError(f"Unknown result fields: {', '.join(sorted(missing))}")
            retained = list(fields)
            if limits:
                retained.extend(("truncated", "tree_limits"))
            if cursor:
                retained.extend(("truncated", "next_cursor"))
            data = {field: data[field] for field in retained}
        fingerprint_data = data
        prefix = ""
        if output == "text" and limits:
            child_args = await self.tool_arguments("get_node_children")
            child_arg = next(
                (
                    name for name in ("node_uuid", "path")
                    if name in child_args and {"cursor", "page_size"} <= child_args.keys()
                ),
                "",
            )
            prefix = _tree_status(limits, inline_pages, child_arg) + "\n"
            data = {key: value for key, value in data.items() if key != "tree_limits"}
        if output == "text" and cursor:
            prefix = f"… more children. cursor={json_line(cursor)}\n"
            data = {key: value for key, value in data.items() if key != "next_cursor"}
        render_limit = limit
        if paged_children and output == "text" and isinstance(fingerprint_data, dict):
            child_rows = fingerprint_data.get("nodes", [])
            render_limit = max(limit, len(child_rows))
        elif (
            tool in _TREE_TOOLS
            and isinstance(data, dict)
            and isinstance(data.get("objects"), list)
        ):
            render_limit = max(limit, len(data["objects"]))
        if output == "json":
            rendered = json_line(data)
        elif fields and len(fields) > 1:
            rendered = "\n".join(
                f"{key}: {compact_text(item, render_limit)}" for key, item in data.items()
            )
        else:
            rendered = compact_text(data, render_limit)
        if etag or if_none_match:
            defaults = {
                key: arg["default"] for key, arg in spec["args"].items() if "default" in arg
            }
            key = json.dumps(
                [{**defaults, **arguments}, fields or [], limit, output],
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            fingerprint = (
                json_line(fingerprint_data)
                if tool in _TREE_TOOLS or paged_children
                else prefix + rendered
            )
            digest = self.etags.compute(tool, key, fingerprint)
            if if_none_match == digest:
                return _text(
                    json_line({"not_modified": True, "etag": digest})
                    if output == "json"
                    else f"not_modified etag={digest}"
                )
            if output == "json":
                return _text(json_line({"etag": digest, "result": data}))
            prefix = f"etag={digest}\n" + prefix
        if output == "text" and len(prefix.encode()) + len(rendered.encode()) > _TEXT_BYTE_LIMIT:
            if child_list and arguments.get("page_size") == -1:
                prefix += "… output clipped. Request JSON or restart with a positive page_size.\n"
            elif paged_children:
                prefix += "… output clipped. Repeat with output=json before continuing.\n"
            elif tool in _TREE_TOOLS:
                prefix += "… output clipped. Repeat with output=json and explicit tree bounds.\n"
            else:
                prefix += "… output clipped. Narrow fields or request JSON.\n"
            byte_budget = _TEXT_BYTE_LIMIT - len(prefix.encode())
            rendered = rendered.encode()[:byte_budget].decode("utf-8", errors="ignore")
            if tool in _TREE_TOOLS or paged_children:
                rendered = rendered.rpartition("\n")[0]
        return _text(prefix + rendered)

    def register_agent_tools(self) -> None:
        if not self.compact:
            return
        read = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
        edit = ToolAnnotations(readOnlyHint=False, destructiveHint=True)

        @self.tool(annotations=read, output_schema=None)
        async def discover_tools(
            ctx: Context, query: str = "", category: str = "", offset: int = 0, limit: int = 20
        ) -> ToolResult:
            """Search engine tools by words or category. Rows give name, effect and category."""
            visible = await self.visible_engine_tools(ctx)
            visible_tools = {entry.name for entry in visible}
            listing = self.discover(query, category, offset, limit, visible_tools=visible_tools)
            return _text(listing)

        @self.tool(annotations=read, output_schema=None)
        async def tool_help(tool: str, ctx: Context, full: bool = False) -> ToolResult:
            """Show one engine tool's signature, or its full MCP descriptor as JSON."""
            if tool not in self.catalog:
                raise ToolError(f"Unknown tool {tool}")
            if full:
                return _text(json_line(await self._agent_catalog.descriptor(tool, ctx)))
            visible = await self.visible_engine_tools(ctx)
            if not any(entry.name == tool for entry in visible):
                raise ToolError(f"Unknown tool {tool}")
            return _text(self.help_text(tool))

        @self.tool(annotations=read, output_schema=None)
        async def read_game_tool(
            tool: str,
            args: dict[str, JsonValue] | None = None,
            output: Output = "text",
            fields: list[str] | None = None,
            limit: int = 50,
            etag: bool = False,
            if_none_match: str = "",
        ) -> ToolResult:
            """Read live game state with optional result field selection and compact trees."""
            return await self.invoke(
                tool,
                args or {},
                write=False,
                output=output,
                fields=fields,
                limit=limit,
                etag=etag,
                if_none_match=if_none_match,
            )

        @self.tool(annotations=edit, output_schema=None)
        async def edit_game_tool(
            tool: str,
            args: dict[str, JsonValue] | None = None,
            output: Output = "text",
            limit: int = 50,
        ) -> ToolResult:
            """Run a modifying tool once. Use execute_batch for supported transactional edits."""
            return await self.invoke(tool, args or {}, write=True, output=output, limit=limit)
