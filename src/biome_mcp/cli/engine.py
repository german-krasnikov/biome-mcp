"""CLI for DSL-backed engine adapters using the same typed calls as MCP."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
from pathlib import Path

from fastmcp.exceptions import ToolError, ValidationError
from mcp_types import ImageContent, TextContent

from biome_mcp.mcp.skills import BatchSkill


def engine_cli(
    create_server, bridge_type, catalog, *, batch_skill: BatchSkill | None = None
) -> int:
    parser = argparse.ArgumentParser(description="Inspect or control the selected engine project")
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="Run the MCP stdio server")
    serve.add_argument("--profile", choices=("compact", "full"), default="compact")
    if batch_skill:
        skills = sub.add_parser("skills", help="Read installed adapter skills offline")
        skills.add_argument("name", nargs="?", choices=[batch_skill.name])
    sub.add_parser("doctor", help="Report connection and project identity")
    listing = sub.add_parser("list", help="List tool names or filter the local catalog")
    listing.add_argument("query", nargs="?", default="")
    listing.add_argument("--category", default="")
    info = sub.add_parser("describe", help="Inspect one tool's arguments offline")
    info.add_argument("tool")
    call = sub.add_parser("call", help="Call a named tool with a JSON object")
    call.add_argument("tool")
    call.add_argument("args", nargs="?", default="{}", help="JSON object, or - to read stdin")
    tree = sub.add_parser("tree", help="Read the native compact scene hierarchy")
    if "get_world_tree" in catalog:
        tree.add_argument(
            "--world", action="store_true", help="Read the 3D world instead of Scene2D"
        )
    tree.add_argument("--children", action="store_true", help="Page direct children")
    tree.add_argument("--cursor", default="", help="Continue a --children page")
    tree.add_argument("--depth", type=int)
    tree.add_argument("--root")
    tree.add_argument(
        "--ids",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Include stable IDs in text trees (enabled by default)",
    )
    tree.add_argument("--summary", action="store_true")
    for command in (tree, call):
        command.add_argument(
            "--json", action="store_true", help="Return a single machine-readable result"
        )
        command.add_argument("--limit", type=int, help="Maximum text rows or tree nodes")
        command.add_argument("--fields", help="Keep only these comma-separated result keys")
        command.add_argument(
            "--etag", action="store_true", help="Include a read-result fingerprint"
        )
        command.add_argument(
            "--if-none-match", default="", help="Return a short response for an unchanged read"
        )
    call.add_argument("--image", type=Path, help="Save returned image data in a new file")
    options = parser.parse_args()
    if options.command in (None, "serve"):
        create_server(compact=getattr(options, "profile", "compact") == "compact").run(
            transport="stdio", show_banner=False
        )
        return 0
    if options.command == "skills" and batch_skill:
        if options.name:
            sys.stdout.write(batch_skill.instructions)
        else:
            print(f"{batch_skill.name}\t{batch_skill.description}")
        return 0
    if options.command == "list":
        words = options.query.casefold().split()
        for name, spec in sorted(catalog.items()):
            if (
                not options.category or spec["category"].casefold() == options.category.casefold()
            ) and all(word in (name + " " + spec["summary"]).casefold() for word in words):
                print(name)
        return 0

    async def execute() -> int:
        bridge = bridge_type()
        try:
            if options.command == "doctor":
                status = await bridge.probe_status()
                print(json.dumps(status, ensure_ascii=False))
                return int(status.get("state") != "Up")
            server = create_server(bridge)
            if options.command == "describe":
                print(server.help_text(options.tool))
                return 0
            if options.command == "tree":
                world = getattr(options, "world", False)
                children = getattr(options, "children", False)
                cursor = getattr(options, "cursor", "")
                if cursor and not children:
                    raise ValueError("--cursor requires --children")
                if children and options.summary:
                    raise ValueError("--summary is unavailable for child pages")
                if children and options.depth is not None:
                    raise ValueError(
                        "--children reads only direct children and cannot use --depth"
                    )
                read_limit = options.limit if options.limit is not None else 50
                tool = "get_world_tree" if world else "get_scene_tree"
                supported = await server.tool_arguments(tool)
                if children and not world and "children_only" not in supported:
                    tool = "get_node_children"
                    supported = await server.tool_arguments(tool)
                    if "cursor" not in supported:
                        raise ValueError("This adapter does not support scene child pages")
                    child_arg = next(
                        (name for name in ("node_uuid", "path") if name in supported), None
                    )
                    if child_arg is None and options.root is not None:
                        raise ValueError(f"--root is not supported by {tool}")
                    if child_arg == "node_uuid" and not options.root:
                        raise ValueError("Use --root with a node UUID to page its children")
                    args = {"cursor": cursor}
                    if child_arg is not None:
                        args[child_arg] = options.root or "/"
                    if "page_size" in supported:
                        args["page_size"] = read_limit
                    if options.ids is not None:
                        flag = "--ids" if options.ids else "--no-ids"
                        if "include_ids" not in supported:
                            raise ValueError(f"{flag} is not supported by {tool}")
                        args["include_ids"] = options.ids
                else:
                    args = {}
                    for flag, name, value in (
                        ("--root", "root_id", options.root),
                        ("--depth", "depth", options.depth),
                        ("--ids" if options.ids else "--no-ids", "include_ids", options.ids),
                        ("--summary", "format", "summary" if options.summary else None),
                        ("--children", "children_only", True if children else None),
                        ("--cursor", "cursor", cursor or None),
                    ):
                        if value is not None:
                            if name not in supported:
                                raise ValueError(f"{flag} is not supported by {tool}")
                            args[name] = value
                    if "root_id" in supported:
                        args.setdefault("root_id", "")
                    if "format" in supported:
                        args.setdefault("format", "json" if options.json else "text")
                    if "max_nodes" in supported and (
                        options.limit is not None or not options.json or children
                    ):
                        args["max_nodes"] = read_limit
                    if children and "cursor" in supported:
                        args.setdefault("cursor", "")
            else:
                tool = options.tool
                args = json.loads(sys.stdin.read() if options.args == "-" else options.args)
                if not isinstance(args, dict):
                    raise ValueError("Tool arguments must be a JSON object")
            if tool not in catalog:
                raise ValueError(f"Unknown tool {tool}")
            write = catalog[tool]["effect"] != "RO"
            if write and (options.etag or options.if_none_match or options.fields):
                raise ValueError("Result fields and conditional reads apply to read tools only")
            image_file = getattr(options, "image", None)
            if image_file and image_file.exists():
                raise ValueError(f"Output file already exists: {image_file}")
            result = await server.invoke(
                tool,
                args,
                write=write,
                output="json" if options.json else "text",
                fields=options.fields.split(",") if options.fields else None,
                limit=(
                    min(options.limit, 1000)
                    if options.command == "tree" and options.limit is not None
                    else options.limit
                    if options.limit is not None
                    else 50
                ),
                etag=options.etag,
                if_none_match=options.if_none_match,
            )
            for item in result.content:
                if isinstance(item, TextContent):
                    print(item.text, file=sys.stderr if result.is_error else sys.stdout)
                elif isinstance(item, ImageContent):
                    if image_file:
                        with image_file.open("xb") as file:
                            file.write(base64.b64decode(item.data, validate=True))
                    meta = dict(result.structured_content or {}, mime_type=item.mime_type)
                    if image_file:
                        meta["file"] = str(image_file)
                    print(json.dumps(meta, separators=(",", ":")))
            return int(bool(result.is_error))
        finally:
            await bridge.disconnect()

    try:
        return asyncio.run(execute())
    except (ValueError, OSError, ToolError, ValidationError) as error:
        print(str(error), file=sys.stderr)
        return 1
