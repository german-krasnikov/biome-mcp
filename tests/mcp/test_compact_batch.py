"""Public compact batch dispatch uses the runtime schema without changing the wire form."""

import json

import pytest
from fastmcp import Client
from pydantic import JsonValue

from biome_mcp.mcp.agent_surface import AgentMCP


@pytest.mark.parametrize("shape", ["commands", "ops", "json"])
async def test_batch_applies_native_tree_budget(shape):
    calls = []
    catalog = {
        "execute_batch": {"effect": "RW", "args": {"stale": {}}},
        "get_scene_tree": {"effect": "RO", "args": {}},
    }
    server = AgentMCP("tree-budget", catalog=catalog, compact=True)

    @server.tool()
    def get_scene_tree(format: str = "json", max_nodes: int = -1, include_ids: bool = False):
        pytest.fail("Normalizing a batch must not execute a separate tree read")

    if shape == "ops":
        @server.tool()
        def execute_batch(ops: list[JsonValue]) -> dict:
            calls.append(ops)
            return {"ok": True}
    elif shape == "commands":
        @server.tool()
        def execute_batch(commands: list[JsonValue]) -> dict:
            calls.append(commands)
            return {"ok": True}
    else:
        @server.tool()
        def execute_batch(commands: str) -> dict:
            calls.append(json.loads(commands))
            return {"ok": True}

    server.register_agent_tools()
    entries = [
        {"cmd": "get_scene_tree", "args": {"depth": 2}},
        {"cmd": "rename_node", "args": {"name": "new"}},
        {
            "cmd": "get_scene_tree",
            "args": {"format": "json", "max_nodes": 9, "include_ids": False},
        },
    ]
    defaults = {"format": "text", "max_nodes": 4, "include_ids": True}
    expected = [
        {"cmd": "get_scene_tree", "args": {"depth": 2, **defaults}},
        entries[1],
        entries[2],
    ]
    if shape == "ops":
        entries.extend(["get_scene_tree", {"cmd": "get_scene_tree", "max_nodes": 7}])
        expected.extend([
            {"cmd": "get_scene_tree", "args": defaults},
            {"cmd": "get_scene_tree", **defaults, "max_nodes": 7},
        ])
    field = "ops" if shape == "ops" else "commands"
    args = {field: json.dumps(entries) if shape == "json" else entries}
    original = json.dumps(args)
    async with Client(server) as client:
        for output in ("json", "text"):
            result = await client.call_tool(
                "edit_game_tool",
                {"tool": "execute_batch", "args": args, "limit": 4, "output": output},
            )
            assert not result.is_error
    assert calls == [entries, expected]
    assert json.dumps(args) == original


@pytest.mark.parametrize("commands", ["get_scene_tree depth=2", '[{"malformed":]', "{}"])
async def test_non_json_array_batch_string_is_unchanged(commands):
    catalog = {"execute_batch": {"effect": "RW", "args": {}}}
    server = AgentMCP("text-batch", catalog=catalog, compact=True)

    @server.tool()
    def execute_batch(commands: str) -> dict:
        return {"received": commands}

    result = await server.invoke("execute_batch", {"commands": commands}, write=True)
    assert result.content[0].text == commands


async def test_nested_ops_keep_the_budget_of_the_direct_compact_tree_read():
    reads = []
    batches = []
    catalog = {"execute_batch": {"effect": "RW"}, "get_scene_tree": {"effect": "RO"}}
    server = AgentMCP("tree-budget", catalog=catalog, compact=True)

    @server.tool()
    def get_scene_tree(format: str = "legacy", max_nodes: int = -1, include_ids: bool = False):
        reads.append({"format": format, "max_nodes": max_nodes, "include_ids": include_ids})
        return "tree"

    @server.tool()
    def execute_batch(ops: list[JsonValue]) -> str:
        batches.append(ops)
        return "batch"

    server.register_agent_tools()
    entries = [
        {"cmd": "execute_batch", "args": {"ops": [
            {"cmd": "get_scene_tree", "args": {"depth": 2}},
            {"cmd": "rename_node", "args": {"name": "new"}},
            {"cmd": "execute_batch", "tag": "kept", "ops": [
                "get_scene_tree",
                {"cmd": "get_scene_tree", "format": "json", "max_nodes": 7, "include_ids": False},
                None,
            ]},
        ]}},
        {"cmd": "execute_batch", "args": "invalid"},
    ]
    original = json.dumps(entries)
    async with Client(server) as client:
        read = await client.call_tool("read_game_tool", {"tool": "get_scene_tree", "limit": 4})
        write = await client.call_tool("edit_game_tool", {
            "tool": "execute_batch", "limit": 4, "args": {"ops": entries},
        })
    assert not read.is_error and not write.is_error
    expected = {"format": "text", "max_nodes": 4, "include_ids": True}
    assert reads == [expected]
    assert batches == [[
        {"cmd": "execute_batch", "args": {"ops": [
            {"cmd": "get_scene_tree", "args": {"depth": 2, **expected}},
            entries[0]["args"]["ops"][1],
            {"cmd": "execute_batch", "tag": "kept", "ops": [
                {"cmd": "get_scene_tree", "args": expected},
                entries[0]["args"]["ops"][2]["ops"][1],
                None,
            ]},
        ]}},
        entries[1],
    ]]
    assert json.dumps(entries) == original
