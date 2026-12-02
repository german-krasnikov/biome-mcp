"""Audit default MCP stdio and installed CLI output against native engine fixtures."""

import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import tiktoken
from mcp.types import (
    LATEST_PROTOCOL_VERSION,
    CallToolResult,
    ImageContent,
    ListToolsResult,
    TextContent,
)

ADVERTISED = {"discover_tools", "tool_help", "read_game_tool", "edit_game_tool"}
PNG = b"\x89PNG\r\n\x1a\n"


class Stdio:
    def __init__(self, process):
        self.process = process
        self.next_id = 0
        self.last_response = None

    async def send(self, message):
        self.process.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
        await self.process.stdin.drain()

    async def request(self, method, params=None):
        self.next_id += 1
        await self.send({"id": self.next_id, "method": method, "params": params or {}})
        async with asyncio.timeout(30):
            while line := await self.process.stdout.readline():
                message = json.loads(line)
                if message.get("id") != self.next_id:
                    continue
                assert "error" not in message, (method, message)
                self.last_response = line.decode()
                return message["result"]
        raise RuntimeError(f"MCP server disconnected during {method}")

    async def list_tools(self):
        return ListToolsResult.model_validate(await self.request("tools/list"))

    async def call_tool(self, name, arguments):
        result = await self.request("tools/call", {"name": name, "arguments": arguments})
        return CallToolResult.model_validate(result)


@asynccontextmanager
async def session(executable, env, *args):
    process = await asyncio.create_subprocess_exec(
        executable,
        *args,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=32 * 1024 * 1024,
    )
    client = Stdio(process)
    try:
        await client.request(
            "initialize",
            {
                "protocolVersion": LATEST_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "live-engine-efficiency", "version": "1"},
            },
        )
        await client.send({"method": "notifications/initialized"})
        yield client
    finally:
        if process.returncode is None:
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 4)
            except TimeoutError:
                process.kill()
                await process.wait()


async def call(client, name, **arguments):
    result = await client.call_tool(name, arguments)
    assert not result.is_error, (name, arguments, result)
    return result


def plain(result):
    assert result.structured_content is None, result
    assert len(result.content) == 1 and isinstance(result.content[0], TextContent), result
    return result.content[0].text


def measure(label, value):
    tokens = len(tiktoken.get_encoding("o200k_base").encode(value, disallowed_special=()))
    size = len(value.encode())
    print(f"{label:27s} {size:7,d} bytes {tokens:7,d} tokens", flush=True)
    return size, tokens


def improvement(legacy, compact):
    assert compact[0] < legacy[0] and compact[1] < legacy[1], (legacy, compact)


async def cli(executable, env, *arguments):
    process = await asyncio.create_subprocess_exec(
        executable,
        *arguments,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(30):
            output, error = await process.communicate()
    except TimeoutError:
        process.kill()
        await process.wait()
        raise
    assert process.returncode == 0, (arguments, error.decode(), output.decode())
    return output.decode()


def subtree_target(engine, data):
    if engine == "libgdx":
        target = next(row for row in data["objects"] if row["children_count"])
        child = next(row for row in data["objects"] if row["parent_id"] == target["id"])
        return target["id"], target["name"], child["name"]
    target = next(row for row in data["root"]["children"] if row["children"])
    return target["uuid"], target["name"], target["children"][0]["name"]


async def audit(engine, project, executable):
    env = {**os.environ, f"{engine.upper()}_MCP_PROJECT_PATH": str(project)}
    spec = "get_world_tree" if engine == "libgdx" else "get_scene_tree"
    capture_tool = "screenshot_game" if engine == "libgdx" else "screenshot"
    cli_tree = ["tree", "--world"] if engine == "libgdx" else ["tree"]
    print(f"\n{engine} on {project}", flush=True)

    async with session(executable, env, "serve", "--profile", "full") as full:
        full_list = await full.list_tools()
        full_list_wire = full.last_response
        assert spec in {tool.name for tool in full_list.tools}
        assert not ADVERTISED.intersection(tool.name for tool in full_list.tools)
        legacy_tree = await call(full, spec)
        legacy_tree_wire = full.last_response
        assert legacy_tree.structured_content is not None, legacy_tree
        assert legacy_tree.content and isinstance(legacy_tree.content[0], TextContent)

    async with session(executable, env) as default:

        async def read(tool=spec, **args):
            return await call(default, "read_game_tool", tool=tool, **args)

        compact_list = await default.list_tools()
        assert {tool.name for tool in compact_list.tools} == ADVERTISED, compact_list
        improvement(
            measure("MCP full tools/list", full_list_wire),
            measure("MCP default tools/list", default.last_response),
        )

        discovery = await call(default, "discover_tools", query=spec, category="SCENE", limit=1)
        discovery_wire = default.last_response
        paged = await call(default, "discover_tools", category="SCENE", limit=1)
        assert "next offset 1" in plain(paged)
        discovery_text = plain(discovery)
        assert spec in discovery_text and "root_id" not in discovery_text, discovery
        help_result = await call(default, "tool_help", tool=spec)
        help_text = plain(help_result)
        assert all(arg in help_text for arg in ("root_id", "max_nodes", "include_ids")), (
            help_result
        )
        measure("MCP discovery", discovery_wire)
        measure("MCP single-tool help", default.last_response)

        compact_tree = await read()
        compact_text = plain(compact_tree)
        improvement(
            measure("MCP legacy tree", legacy_tree_wire),
            measure("MCP default tree", default.last_response),
        )
        target, label, child = subtree_target(engine, legacy_tree.structured_content)
        assert label in compact_text and child in compact_text and target not in compact_text, (
            compact_text
        )
        identified = plain(await read(args={"include_ids": True}))
        assert target in identified, identified
        narrowed = plain(await read(args={"root_id": target, "depth": 0, "include_ids": True}))
        assert label in narrowed and target in narrowed and child not in narrowed, narrowed
        summary = plain(await read(args={"format": "summary", "root_id": target}))
        assert child not in summary, summary
        requested_json = plain(await read(output="json"))
        assert json.loads(requested_json) == legacy_tree.structured_content

        narrowed_json = plain(
            await read("get_editor_status", fields=["project_path"], output="json")
        )
        assert json.loads(narrowed_json) == {"project_path": str(project)}, narrowed_json

        first = plain(await read(etag=True))
        etag = first.splitlines()[0].removeprefix("etag=")
        assert re.fullmatch(r"[a-f0-9]{12,64}", etag), etag
        repeated = await read(if_none_match=etag)
        assert plain(repeated) == f"not_modified etag={etag}", repeated
        measure("MCP conditional tree hit", default.last_response)
        json_with_etag = json.loads(plain(await read(output="json", etag=True)))
        assert json_with_etag["result"] == legacy_tree.structured_content
        json_hit = await read(output="json", if_none_match=json_with_etag["etag"])
        assert json.loads(plain(json_hit)) == {
            "etag": json_with_etag["etag"],
            "not_modified": True,
        }

        image = await read(capture_tool)
        images = [item for item in image.content if isinstance(item, ImageContent)]
        assert len(images) == 1 and images[0].mime_type == "image/png"
        assert base64.b64decode(images[0].data, validate=True).startswith(PNG)
        assert not image.structured_content or "data" not in image.structured_content
        assert all(
            "iVBORw0KGgo" not in item.text
            for item in image.content
            if isinstance(item, TextContent)
        )

        cli_listing = await cli(executable, env, "list", "tree", "--category", "SCENE")
        assert spec in cli_listing.splitlines() and "root_id" not in cli_listing, cli_listing
        cli_help = await cli(executable, env, "describe", spec)
        assert help_text.strip() == cli_help.strip(), cli_help
        cli_compact = await cli(executable, env, *cli_tree)
        cli_json = await cli(executable, env, *cli_tree, "--json")
        assert cli_compact.strip() == compact_text.strip(), cli_compact
        assert json.loads(cli_json) == legacy_tree.structured_content
        improvement(measure("CLI JSON tree", cli_json), measure("CLI default tree", cli_compact))
        measure("CLI discovery", cli_listing)
        measure("CLI single-tool help", cli_help)
        cli_etag = await cli(executable, env, *cli_tree, "--etag")
        assert cli_etag.strip() == first.strip(), cli_etag
        assert (await cli(executable, env, *cli_tree, "--if-none-match", etag)).strip() == plain(
            repeated
        )
        cli_subtree = await cli(
            executable, env, *cli_tree, "--ids", "--root", target, "--depth", "0"
        )
        assert cli_subtree.strip() == narrowed.strip(), cli_subtree
        cli_fields = await cli(
            executable, env, "call", "get_editor_status", "--fields", "project_path", "--json"
        )
        assert json.loads(cli_fields) == {"project_path": str(project)}
        with TemporaryDirectory(prefix="biome-compact-image-") as directory:
            png = Path(directory) / "capture.png"
            metadata = await cli(executable, env, "call", capture_tool, "--image", str(png))
            assert json.loads(metadata)[
                "mime_type"
            ] == "image/png" and png.read_bytes().startswith(PNG)
            assert "iVBORw0KGgo" not in metadata

        batch_args = {
            "commands": [
                {"cmd": "get_scene_tree", "args": {"depth": 0}},
                {"cmd": "get_scene_tree", "args": {"depth": 1}},
            ]
        }
        batch = await call(
            default, "edit_game_tool", tool="execute_batch", args=batch_args, output="json"
        )
        batch_data = json.loads(plain(batch))
        assert len(batch_data["results"]) == 2, batch_data
        cli_batch = await cli(
            executable, env, "call", "execute_batch", json.dumps(batch_args), "--json"
        )
        assert json.loads(cli_batch) == batch_data

        compact_batch = plain(
            await call(default, "edit_game_tool", tool="execute_batch", args=batch_args)
        )
        assert '"children":' not in compact_batch and '"root":' not in compact_batch
        assert (
            await cli(executable, env, "call", "execute_batch", json.dumps(batch_args))
        ).strip() == compact_batch.strip()

        if engine == "libgdx":
            marker = "Efficiency audit marker"
            await call(
                default,
                "edit_game_tool",
                tool="create_world_primitive",
                args={"name": marker, "primitive": "group"},
            )
            changed = plain(await read(if_none_match=etag))
            assert (
                changed.startswith("etag=")
                and not changed.startswith(f"etag={etag}\n")
                and marker in changed
            ), changed
            cli_changed = await cli(executable, env, *cli_tree, "--if-none-match", etag)
            assert cli_changed.strip() == changed.strip(), cli_changed
            unconditional = plain(await read())
            assert unconditional == changed.split("\n", 1)[1]
            assert (await cli(executable, env, *cli_tree)).strip() == unconditional.strip()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("cocos", "libgdx"))
    parser.add_argument("--project", type=Path, help="Open Cocos project to read")
    parser.add_argument(
        "--libgdx-repo",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "biome-libgdx-mcp",
    )
    parser.add_argument("--cli", help="Path to installed engine CLI")
    args = parser.parse_args()
    executable = args.cli or shutil.which(f"{args.engine}-mcp")
    if not executable:
        parser.error(f"Install {args.engine}-mcp or provide --cli")
    if args.engine == "cocos":
        if args.project is None:
            parser.error("--project must identify an open Cocos project")
        await audit(args.engine, args.project.resolve(strict=True), executable)
        return
    sys.path.insert(0, str(args.libgdx_repo / "tests"))
    from run_3d import world_desktop

    with TemporaryDirectory(prefix="biome-libgdx-compact-") as path:
        directory = Path(path).resolve()
        async with world_desktop(directory):
            await audit(args.engine, directory, executable)


if __name__ == "__main__":
    asyncio.run(main())
