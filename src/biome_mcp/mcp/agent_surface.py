"""Small agent-facing catalog with typed dispatch to the complete engine API."""

from __future__ import annotations

import json
from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations
from pydantic import JsonValue

from biome_mcp.mcp.cache import ETagStore
from biome_mcp.mcp.compose import CompactMCP

Output = Literal["text", "json"]
AGENT_TOOLS = frozenset({"discover_tools", "tool_help", "read_game_tool", "edit_game_tool"})


def json_line(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _text(value: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=value)])


def _cell(value: Any) -> str:
    if isinstance(value, str):
        return json_line(value)[1:-1]
    return json_line(value)


def compact_text(value: Any, limit: int) -> str:
    """Common row keys appear once. String leaves retain their line boundaries."""
    if isinstance(value, dict):
        if isinstance(value.get("text"), str) and value.get("format") in {"text", "summary"}:
            return value["text"]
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
        self.etags = ETagStore()

    async def list_tools(self):
        tools = await super().list_tools()
        if self.compact:
            return [tool for tool in tools if tool.name in AGENT_TOOLS]
        return tools

    def discover(
        self, query: str = "", category: str = "", offset: int = 0, limit: int = 20
    ) -> str:
        if offset < 0 or not 1 <= limit <= 100:
            raise ToolError("Use offset >= 0 and limit 1..100")
        words = query.casefold().split()
        results = []
        for name, spec in sorted(self.catalog.items()):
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
    ) -> CallToolResult:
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
        if tool in {"get_scene_tree", "get_world_tree"} and output == "text" and not fields:
            arguments.setdefault("format", "text")
            arguments.setdefault("max_nodes", limit)
        if (
            tool == "execute_batch"
            and output == "text"
            and isinstance(arguments.get("commands"), list)
        ):
            commands = []
            for entry in arguments["commands"]:
                if (
                    isinstance(entry, dict)
                    and entry.get("cmd") in ("get_scene_tree", "get_world_tree")
                    and isinstance(entry.get("args", {}), dict)
                ):
                    entry = {
                        **entry,
                        "args": {"format": "text", "max_nodes": limit, **entry.get("args", {})},
                    }
                commands.append(entry)
            arguments["commands"] = commands
        result = await super().call_tool(tool, arguments)
        if (
            not isinstance(result, CallToolResult)
            or result.is_error
            or any(isinstance(i, ImageContent) for i in result.content)
        ):
            return result
        data = result.structured_content
        if data is None:
            return result
        if fields:
            missing = set(fields) - data.keys()
            if missing:
                raise ToolError(f"Unknown result fields: {', '.join(sorted(missing))}")
            data = {field: data[field] for field in fields}
        if output == "json":
            rendered = json_line(data)
        elif fields and len(fields) > 1:
            rendered = "\n".join(
                f"{key}: {compact_text(item, limit)}" for key, item in data.items()
            )
        else:
            rendered = compact_text(data, limit)
        if output == "text" and len(rendered) > 16000:
            rendered = rendered[:16000] + "\n… output clipped; narrow fields or request json"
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
            digest = self.etags.compute(tool, key, rendered)
            if if_none_match == digest:
                return _text(
                    json_line({"not_modified": True, "etag": digest})
                    if output == "json"
                    else f"not_modified etag={digest}"
                )
            if output == "json":
                return _text(json_line({"etag": digest, "result": data}))
            rendered = f"etag={digest}\n" + rendered
        return _text(rendered)

    def register_agent_tools(self) -> None:
        if not self.compact:
            return
        read = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
        edit = ToolAnnotations(readOnlyHint=False, destructiveHint=True)

        @self.tool(annotations=read)
        def discover_tools(
            query: str = "", category: str = "", offset: int = 0, limit: int = 20
        ) -> CallToolResult:
            """Search engine tools by words or category. Rows give name, effect and category."""
            return _text(self.discover(query, category, offset, limit))

        @self.tool(annotations=read)
        def tool_help(tool: str) -> CallToolResult:
            """Show a single engine tool's typed parameters, defaults and effect."""
            return _text(self.help_text(tool))

        @self.tool(annotations=read)
        async def read_game_tool(
            tool: str,
            args: dict[str, JsonValue] | None = None,
            output: Output = "text",
            fields: list[str] | None = None,
            limit: int = 50,
            etag: bool = False,
            if_none_match: str = "",
        ) -> CallToolResult:
            (
                "Read live game state. Trees default to compact text. "
                "Optional fields select result keys."
            )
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

        @self.tool(annotations=edit)
        async def edit_game_tool(
            tool: str,
            args: dict[str, JsonValue] | None = None,
            output: Output = "text",
            limit: int = 50,
        ) -> CallToolResult:
            """Run a modifying tool once. Use execute_batch for supported transactional edits."""
            return await self.invoke(tool, args or {}, write=True, output=output, limit=limit)
