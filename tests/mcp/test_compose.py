"""CompactMCP: schema hooks, strict args, and helper functions."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from biome_mcp.mcp.compose import (
    CompactMCP,
    apply_schema_hooks,
    descriptor_to_annotations,
    forbid_extra_properties,
    inject_descriptions,
    inject_extras,
    strip_titles,
)
from biome_mcp.models.descriptor import CommandDescriptor, CommandEffect


def test_strip_titles():
    schema = {"title": "Root", "properties": {"a": {"title": "A", "type": "string"}}}
    strip_titles("t", schema)
    assert "title" not in schema
    assert "title" not in schema["properties"]["a"]


def test_forbid_extra_properties():
    schema = {"properties": {"a": {"type": "string"}}}
    forbid_extra_properties("t", schema)
    assert schema["additionalProperties"] is False


def test_forbid_extra_properties_no_overwrite():
    schema = {"properties": {"a": {}}, "additionalProperties": True}
    forbid_extra_properties("t", schema)
    assert schema["additionalProperties"] is True


def test_forbid_extra_properties_no_props():
    schema: dict = {}
    forbid_extra_properties("t", schema)
    assert "additionalProperties" not in schema


def test_inject_descriptions():
    hook = inject_descriptions(
        by_tool={"tool1": {"path": "The object path"}},
        common={"timeout": "Max seconds"},
    )
    schema = {"properties": {"path": {}, "timeout": {}, "other": {}}}
    hook("tool1", schema)
    assert schema["properties"]["path"]["description"] == "The object path"
    assert schema["properties"]["timeout"]["description"] == "Max seconds"
    assert "description" not in schema["properties"]["other"]


def test_inject_descriptions_no_overwrite():
    hook = inject_descriptions(by_tool={"t": {"a": "new"}})
    schema = {"properties": {"a": {"description": "existing"}}}
    hook("t", schema)
    assert schema["properties"]["a"]["description"] == "existing"


def test_inject_extras():
    hook = inject_extras(by_tool={"t": {"path": {"pattern": "^/.*"}}})
    schema = {"properties": {"path": {"type": "string"}}}
    hook("t", schema)
    assert schema["properties"]["path"]["pattern"] == "^/.*"


def test_inject_extras_no_overwrite():
    hook = inject_extras(by_tool={"t": {"a": {"pattern": "new"}}})
    schema = {"properties": {"a": {"pattern": "existing"}}}
    hook("t", schema)
    assert schema["properties"]["a"]["pattern"] == "existing"


@pytest.mark.anyio
async def test_compact_mcp_add_tool_applies_hooks():
    hooks_called: list[tuple[str, dict]] = []

    def spy_hook(name: str, schema: dict) -> None:
        hooks_called.append((name, dict(schema)))

    server = CompactMCP("test", schema_hooks=[forbid_extra_properties, spy_hook])

    def my_tool(x: str) -> str:
        return x

    server.add_tool(my_tool)
    assert len(hooks_called) == 1
    assert hooks_called[0][0] == "my_tool"
    tool = server._tool_manager._tools["my_tool"]
    assert tool.parameters.get("additionalProperties") is False


@pytest.mark.anyio
async def test_compact_mcp_structured_output_default_false():
    server = CompactMCP("test")

    def my_tool(x: str) -> str:
        return x

    server.add_tool(my_tool)
    tool = server._tool_manager._tools["my_tool"]
    assert tool.output_schema is None


@pytest.mark.anyio
async def test_compact_mcp_reject_unknown_args():
    server = CompactMCP("test", schema_hooks=[forbid_extra_properties], reject_unknown_args=True)

    def my_tool(x: str) -> str:
        return x

    server.add_tool(my_tool)
    with pytest.raises(ToolError, match="unknown argument.*bogus"):
        await server.call_tool("my_tool", {"x": "ok", "bogus": "bad"})


@pytest.mark.anyio
async def test_compact_mcp_no_reject_by_default():
    server = CompactMCP("test", schema_hooks=[forbid_extra_properties])

    def my_tool(x: str) -> str:
        return x

    server.add_tool(my_tool)
    result = await server.call_tool("my_tool", {"x": "ok", "bogus": "ignored"})
    assert result is not None


def test_apply_schema_hooks():
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("test")

    def my_tool(a: str) -> str:
        return a

    server.add_tool(my_tool)
    apply_schema_hooks(server, [forbid_extra_properties, strip_titles])
    tool = server._tool_manager._tools["my_tool"]
    assert tool.parameters.get("additionalProperties") is False
    assert "title" not in tool.parameters


def test_auto_title():
    server = CompactMCP("test")

    def find_objects(query: str) -> str:
        return query

    server.add_tool(find_objects)
    tool = server._tool_manager._tools["find_objects"]
    assert tool.title == "Find Objects"


# --- ToolAnnotations bridge ---


@pytest.mark.parametrize("effect,blast,expect", [
    (CommandEffect.READ, 0, {"read_only_hint": True, "destructive_hint": False,
                              "idempotent_hint": False, "open_world_hint": False}),
    (CommandEffect.WRITE, 0, {"read_only_hint": False, "destructive_hint": False,
                               "idempotent_hint": False, "open_world_hint": False}),
    (CommandEffect.WRITE, 2, {"read_only_hint": False, "destructive_hint": True,
                               "idempotent_hint": False, "open_world_hint": True}),
    (CommandEffect.IDEMPOTENT_WRITE, 0, {"read_only_hint": False, "destructive_hint": False,
                                          "idempotent_hint": True, "open_world_hint": False}),
    (CommandEffect.IDEMPOTENT_WRITE, 1, {"read_only_hint": False, "destructive_hint": True,
                                          "idempotent_hint": True, "open_world_hint": False}),
])
def test_descriptor_to_annotations(effect, blast, expect):
    desc = CommandDescriptor(
        name="test", namespace="t", summary="t", params=(),
        effect=effect, blast_radius=blast,
    )
    ann = descriptor_to_annotations(desc)
    for field, expected in expect.items():
        assert getattr(ann, field) == expected, f"{field}: {getattr(ann, field)} != {expected}"


@pytest.mark.anyio
async def test_structured_output_passthrough():
    """structured_output=True no longer hardcoded to False."""
    server = CompactMCP("test")

    def my_tool(x: str) -> str:
        return x

    server.add_tool(my_tool, structured_output=True)
    tool = server._tool_manager._tools["my_tool"]
    assert tool.output_schema is not None


# --- truncate_descriptions hook ---


def test_truncate_descriptions_long():
    from biome_mcp.mcp.compose import truncate_descriptions

    hook = truncate_descriptions(max_chars=20)
    schema = {"properties": {"a": {"description": "A" * 30}}}
    hook("t", schema)
    desc = schema["properties"]["a"]["description"]
    assert len(desc) == 20
    assert desc.endswith("…")


def test_truncate_descriptions_short_unchanged():
    from biome_mcp.mcp.compose import truncate_descriptions

    hook = truncate_descriptions(max_chars=80)
    original = "Short description"
    schema = {"properties": {"a": {"description": original}}}
    hook("t", schema)
    assert schema["properties"]["a"]["description"] == original


# --- generate_catalog ---


def test_generate_catalog_groups_by_namespace():
    from biome_mcp.mcp.catalog import generate_catalog

    server = CompactMCP("test")

    def scene_list(query: str) -> str:
        return query

    def scene_find(name: str, tag: str) -> str:
        return name

    def asset_import(path: str) -> str:
        return path

    server.add_tool(scene_list)
    server.add_tool(scene_find)
    server.add_tool(asset_import)
    catalog = generate_catalog(server)
    assert "scene:" in catalog
    assert "asset:" in catalog
    assert "scene_list(query)" in catalog
    assert "scene_find(name,tag)" in catalog
    assert "asset_import(path)" in catalog


# --- ETag short-circuit ---


@pytest.mark.anyio
async def test_etag_short_circuit():
    server = CompactMCP("test", etag_cache=True)

    call_count = 0

    def my_tool(x: str) -> str:
        nonlocal call_count
        call_count += 1
        return "hello world " * 20  # large enough payload

    server.add_tool(my_tool)
    # First call: full result
    r1 = await server.call_tool("my_tool", {"x": "a"})
    text1 = r1.content[0].text
    assert "hello world" in text1
    assert call_count == 1

    # Second call with same args: short-circuit
    r2 = await server.call_tool("my_tool", {"x": "a"})
    text2 = r2.content[0].text
    assert "unchanged" in text2.lower()
    assert "etag:" in text2
    assert len(text2) < len(text1)
    assert call_count == 2  # tool still called, only result is compact
