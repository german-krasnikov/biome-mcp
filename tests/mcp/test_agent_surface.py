import json

import pytest
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from mcp_types import TextContent

from biome_mcp.mcp.agent_surface import AGENT_TOOLS, AgentMCP, compact_text


def test_table_contains_one_header_and_marks_partial_results():
    assert compact_text([{"id": 1, "name": "a\tb"}, {"id": 2, "name": "b"}], 1) == (
        "id\tname\n1\ta\\tb\n… 1 more rows"
    )


@pytest.fixture
def live():
    state = {"name": "First", "reads": 0}
    catalog = {
        "get_scene_tree": {
            "effect": "RO",
            "category": "SCENE",
            "summary": "Read scene tree",
            "args": {
                "format": {"type": "string", "default": "json"},
                "max_nodes": {"type": "int", "default": 1000},
                "root_id": {"type": "string", "default": ""},
            },
        },
        "rename": {"effect": "RW", "category": "SCENE", "summary": "Rename actor", "args": {}},
    }
    server = AgentMCP("test-engine", catalog=catalog, compact=True)

    @server.tool()
    def get_scene_tree(
        format: str = "json", max_nodes: int = 1000, root_id: str = ""
    ) -> ToolResult:
        state["reads"] += 1
        data = (
            {"format": "text", "text": state["name"], "count": 1}
            if format == "text"
            else {"root": {"name": state["name"]}}
        )
        if "tree_limits" in state:
            data.update(truncated=True, tree_limits=state["tree_limits"])
        return ToolResult(
            content=[TextContent(type="text", text=json.dumps(data))], structured_content=data
        )

    @server.tool()
    def rename() -> ToolResult:
        state["name"] = "Second"
        return ToolResult(content=[], structured_content={"name": "Second"})

    server.register_agent_tools()
    return server, state


async def test_progressive_discovery_and_checked_dispatch(live):
    server, state = live
    assert {t.name for t in await server.list_tools()} == AGENT_TOOLS
    for cmd, args in [
        ("discover_tools", {"query": "tree"}),
        ("tool_help", {"tool": "get_scene_tree"}),
    ]:
        result = await server.call_tool(cmd, args)
        assert result.structured_content is None and len(result.content) == 1
        assert "get_scene_tree" in result.content[0].text
    with pytest.raises(ToolError, match="requires edit_game_tool"):
        await server.call_tool("read_game_tool", {"tool": "rename"})
    assert state["name"] == "First"
    direct = await server.call_tool("get_scene_tree", {})
    assert direct.structured_content == {"root": {"name": "First"}}


async def test_plain_output_projection_and_conditionals_read_fresh(live):
    server, state = live
    result = await server.invoke("get_scene_tree", {}, write=False, etag=True)
    tag = result.content[0].text.splitlines()[0].removeprefix("etag=")
    assert (
        result.content[0].text.splitlines()[1:] == ["First"] and result.structured_content is None
    )
    again = await server.invoke(
        "get_scene_tree", {"root_id": "", "format": "text"}, write=False, if_none_match=tag
    )
    assert again.content[0].text == f"not_modified etag={tag}" and state["reads"] == 2
    await server.invoke("rename", {}, write=True)
    updated = await server.invoke("get_scene_tree", {}, write=False, if_none_match=tag)
    assert updated.content[0].text.endswith("\nSecond")
    structured_fields = await server.invoke(
        "get_scene_tree", {}, write=False, fields=["root"], output="json"
    )
    assert json.loads(structured_fields.content[0].text) == {"root": {"name": "Second"}}
    simple = await server.invoke("get_scene_tree", {}, write=False, fields=["root"])
    assert "Second" in simple.content[0].text
    fields = await server.invoke(
        "get_scene_tree", {"format": "text"}, write=False, fields=["text", "count", "format"]
    )
    assert fields.content[0].text == "text: Second\ncount: 1\nformat: text"


async def test_tree_limits_survive_projection_and_text_clipping(live):
    server, state = live
    state["name"] = "\n".join(f"{i} " + "🎮" * 75 for i in range(120))
    limits = {
        "reasons": ["depth"],
        "root_id": "root",
        "depth": 0,
        "max_nodes": 50,
        "resume_roots": ["child"],
    }
    state["tree_limits"] = limits
    projected = await server.invoke(
        "get_scene_tree", {}, write=False, output="json", fields=["root"]
    )
    payload = json.loads(projected.content[0].text)
    assert payload["tree_limits"] == limits and payload["root"]["name"] == state["name"]
    compact = await server.invoke("get_scene_tree", {}, write=False, etag=True)
    text = compact.content[0].text
    assert text.startswith("etag=")
    assert len(text.encode("utf-8")) <= 16000
    assert all(row.endswith("🎮" * 75) for row in text.splitlines()[3:])
    assert "tree incomplete (depth)" in text
    assert 'Continue with root_id="child"' in text
    assert "output clipped" in text and "output=json" in text


async def test_explicit_full_stage_child_list_does_not_skip_rows(live):
    server, _ = live
    server.catalog["get_node_children"] = {"effect": "RO", "args": {"cursor": {"default": ""}}}

    @server.tool()
    def get_node_children(page_size: int = -1, cursor: str = "") -> ToolResult:
        assert (page_size, cursor) == (-1, "")
        return ToolResult(
            content=[], structured_content={"nodes": [{"id": f"id-{i}"} for i in range(55)]}
        )

    result = await server.invoke("get_node_children", {"page_size": -1}, write=False)
    text = result.content[0].text
    assert "id-54" in text and "more rows" not in text


async def test_compact_read_preserves_resource_links(live):
    from mcp_types import ResourceLink

    server, _ = live
    server.catalog["linked"] = {"effect": "RO", "args": {}, "category": "", "summary": ""}

    @server.tool()
    def linked() -> ToolResult:
        return ToolResult(
            content=[ResourceLink(name="detail", uri="biome://detail", type="resource_link")],
            structured_content={"name": "item"},
        )

    result = await server.call_tool("read_game_tool", {"tool": "linked"})
    assert isinstance(result.content[0], ResourceLink)
    assert result.structured_content == {"name": "item"}


def test_cli_refuses_summary_only_child_pages(monkeypatch, capsys):
    import sys
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from biome_mcp.cli.engine import engine_cli

    catalog = {"get_world_tree": {"args": {"children_only": {}, "cursor": {}}}}
    bridge = SimpleNamespace(disconnect=AsyncMock())
    for flag in ([], ["--world"]):
        monkeypatch.setattr(sys, "argv", ["game", "tree", *flag, "--children", "--summary"])
        assert engine_cli(lambda *_: None, lambda: bridge, catalog) == 1
        assert "--summary is unavailable for child pages" in capsys.readouterr().err


@pytest.fixture
def depth_only_server():
    from pydantic import BaseModel, ConfigDict, StrictInt

    from biome_mcp.mcp.compose import forbid_extra_properties

    class Arguments(BaseModel):
        model_config = ConfigDict(extra="forbid")
        depth: StrictInt = 1

    class BatchCommand(BaseModel):
        cmd: str
        args: Arguments

    args = {"depth": {"type": "integer", "default": 1}}
    catalog = {
        "get_scene_tree": {"effect": "RO", "category": "SCENE", "summary": "Tree", "args": args},
        "execute_batch": {
            "effect": "RW", "category": "BATCH", "summary": "Batch", "args": {"commands": {}}
        },
    }
    calls = []
    server = AgentMCP(
        "depth-only",
        catalog=catalog,
        compact=True,
        reject_unknown_args=True,
        schema_hooks=(forbid_extra_properties,),
    )

    @server.tool()
    def get_scene_tree(depth: StrictInt = 1) -> dict:
        calls.append(("tree", depth))
        return {"depth": depth}

    @server.tool()
    def execute_batch(commands: list[BatchCommand]) -> dict:
        calls.append(("batch", [entry.model_dump(exclude_unset=True) for entry in commands]))
        return {"depth": commands[0].args.depth}

    server.register_agent_tools()
    return server, calls


async def test_strict_depth_only_tree_uses_actual_capabilities(depth_only_server):
    from fastmcp import Client

    server, calls = depth_only_server
    # Deliberately stale metadata. The registered schema is the source of callable arguments.
    server.catalog["get_scene_tree"]["args"]["format"] = {"type": "string"}
    async with Client(server) as client:
        for output in ("json", "text"):
            result = await client.call_tool(
                "read_game_tool",
                {"tool": "get_scene_tree", "args": {"depth": 3}, "output": output},
            )
            expected = '{"depth":3}' if output == "json" else "depth: 3"
            assert result.content[0].text == expected

        result = await client.call_tool(
            "read_game_tool",
            {"tool": "get_scene_tree", "args": {"depth": 3, "format": "text"}},
            raise_on_error=False,
        )
        assert result.is_error
        assert "unknown argument(s)" in result.content[0].text
    assert calls == [("tree", 3), ("tree", 3)]


async def test_strict_depth_only_tree_accepts_batch_without_extra_arguments(depth_only_server):
    from fastmcp import Client

    server, calls = depth_only_server
    commands = [{"cmd": "get_scene_tree", "args": {"depth": 3}}]
    async with Client(server) as client:
        result = await client.call_tool("edit_game_tool", {
            "tool": "execute_batch", "args": {"commands": commands}
        })
        assert result.content[0].text == "depth: 3"

        commands[0]["args"]["max_nodes"] = 20
        result = await client.call_tool("edit_game_tool", {
            "tool": "execute_batch", "args": {"commands": commands}
        }, raise_on_error=False)
        assert result.is_error
        assert "max_nodes" in result.content[0].text
    assert calls == [("batch", [{"cmd": "get_scene_tree", "args": {"depth": 3}}])]


@pytest.mark.parametrize("flag", [("--root", "/Root"), ("--summary",), ("--ids",)])
def test_cli_depth_only_tree_uses_supported_arguments_and_rejects_explicit_flags(
    depth_only_server, monkeypatch, capsys, flag
):
    import sys
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from biome_mcp.cli.engine import engine_cli

    server, calls = depth_only_server
    bridge = SimpleNamespace(disconnect=AsyncMock())
    monkeypatch.setattr(sys, "argv", ["game", "tree", "--depth", "2"])
    assert engine_cli(lambda *_: server, lambda: bridge, server.catalog) == 0
    assert capsys.readouterr().out == "depth: 2\n"

    monkeypatch.setattr(sys, "argv", ["game", "tree", *flag])
    assert engine_cli(lambda *_: server, lambda: bridge, server.catalog) == 1
    assert f"{flag[0]} is not supported" in capsys.readouterr().err
    assert calls == [("tree", 2)]


def test_cli_child_pages_use_registered_cursor_despite_stale_catalog(live, monkeypatch, capsys):
    import sys
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from biome_mcp.cli.engine import engine_cli

    server, _ = live
    server.catalog["get_node_children"] = {"effect": "RO", "args": {}}
    bridge = SimpleNamespace(disconnect=AsyncMock())
    command = [
        "game", "tree", "--children", "--root", "/Root", "--cursor", "first",
        "--limit", "2", "--fields", "nodes", "--json", "--etag",
    ]

    monkeypatch.setattr(sys, "argv", command)
    assert engine_cli(lambda *_: server, lambda: bridge, server.catalog) == 1
    assert "does not support scene child pages" in capsys.readouterr().err

    @server.tool()
    def get_node_children(path: str, cursor: str, page_size: int) -> dict:
        assert (path, cursor, page_size) == ("/Root", "first", 2)
        return {"nodes": [{"id": "child"}], "next_cursor": "second", "truncated": True}

    assert engine_cli(lambda *_: server, lambda: bridge, server.catalog) == 0
    response = json.loads(capsys.readouterr().out)
    assert response["result"] == {
        "nodes": [{"id": "child"}], "next_cursor": "second", "truncated": True,
    }

    monkeypatch.setattr(sys, "argv", [*command, "--if-none-match", response["etag"]])
    assert engine_cli(lambda *_: server, lambda: bridge, server.catalog) == 0
    assert json.loads(capsys.readouterr().out) == {"not_modified": True, "etag": response["etag"]}


@pytest.mark.asyncio
async def test_scene_child_page_retains_cursor_and_uses_native_json_for_projection():
    catalog = {
        "get_scene_tree": {"effect": "RO", "category": "SCENE", "summary": "Tree", "args": {}}
    }
    server = AgentMCP("paged-scene", catalog=catalog, compact=True)

    @server.tool(output_schema=None)
    def get_scene_tree(format: str = "legacy", children_only: bool = False) -> ToolResult:
        assert format == "json" and children_only
        return ToolResult(content="children", structured_content={
            "nodes": [{"id": "a"}, {"id": "b"}], "truncated": True, "next_cursor": "page2",
        })

    for output in ("json", "text"):
        page = await server.invoke("get_scene_tree", {"children_only": True}, write=False,
                                   output=output, fields=["nodes"], limit=1)
        content = page.content[0].text
        if output == "json":
            assert json.loads(content) == {"nodes": [{"id": "a"}, {"id": "b"}],
                                           "truncated": True, "next_cursor": "page2"}
        else:
            assert 'cursor="page2"' in content and '\nb' in content


@pytest.mark.parametrize(("output", "supplied", "expected"), [
    ("text", {}, 4),
    ("text", {"max_nodes": 7}, 7),
    ("json", {}, -1),
])
async def test_projected_tree_retains_available_cursor_and_respects_native_budget(
    output, supplied, expected,
):
    server = AgentMCP("projection", catalog={"get_scene_tree": {"effect": "RO"}}, compact=True)
    calls = []

    @server.tool(output_schema=None)
    def get_scene_tree(
        format: str = "legacy", children_only: bool = False, max_nodes: int = -1,
    ) -> ToolResult:
        calls.append((format, children_only, max_nodes))
        return ToolResult(content="children", structured_content={
            "nodes": [{"id": f"child-{i}"} for i in range(8 if max_nodes == -1 else max_nodes)],
            "next_cursor": "page2",
            "other": "not projected",
        })

    result = await server.invoke(
        "get_scene_tree", {"children_only": True, **supplied}, write=False,
        output=output, fields=["nodes"], limit=4,
    )
    assert calls == [("json", True, expected)]
    content = result.content[0].text
    if output == "json":
        assert json.loads(content) == {
            "nodes": [{"id": f"child-{i}"} for i in range(8)], "next_cursor": "page2",
        }
    else:
        assert 'cursor="page2"' in content
        assert [row for row in content.splitlines() if row.startswith("child-")] == [
            f"child-{i}" for i in range(expected)
        ]
        assert "not projected" not in content


def test_cli_tree_selects_native_json_for_text_projection(live, monkeypatch, capsys):
    import sys
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from biome_mcp.cli.engine import engine_cli

    server, _ = live
    bridge = SimpleNamespace(disconnect=AsyncMock())
    monkeypatch.setattr(sys, "argv", ["game", "tree", "--fields", "root"])
    assert engine_cli(lambda *_: server, lambda: bridge, server.catalog) == 0
    captured = capsys.readouterr()
    assert captured.out == "root: First\n"
    assert captured.err == ""
