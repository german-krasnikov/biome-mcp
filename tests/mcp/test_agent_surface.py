import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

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
    ) -> CallToolResult:
        state["reads"] += 1
        data = (
            {"format": "text", "text": state["name"], "count": 1}
            if format == "text"
            else {"root": {"name": state["name"]}}
        )
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(data))], structured_content=data
        )

    @server.tool()
    def rename() -> CallToolResult:
        state["name"] = "Second"
        return CallToolResult(content=[], structured_content={"name": "Second"})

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
