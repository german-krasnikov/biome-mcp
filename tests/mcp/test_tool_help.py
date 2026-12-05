"""Compact tool descriptors over the public MCP client."""

import json
from typing import Annotated, Literal

import pytest
from fastmcp import Client
from fastmcp.server.middleware import Middleware
from mcp_types import TextContent, ToolAnnotations
from pydantic import BaseModel, Field

from biome_mcp.mcp.agent_surface import AGENT_TOOLS, AgentMCP
from biome_mcp.mcp.compose import forbid_extra_properties, inject_descriptions


class TreeBounds(BaseModel):
    depth: int = Field(ge=0, le=12)
    roots: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)


class TreeResult(BaseModel):
    count: int = Field(ge=0)


@pytest.mark.parametrize("mode", ["2026-07-28", "legacy"])
async def test_full_tool_help_matches_direct_wire_descriptor(mode):
    array_schema = {
        "type": "array",
        "items": {"$ref": "#/$defs/Count"},
        "$defs": {"Count": {"type": "integer", "minimum": 0}},
    }
    nullable_schema = {
        "type": ["object", "null"],
        "properties": {"count": {"type": "integer"}},
    }

    class ArrayResultSchema(Middleware):
        async def on_list_tools(self, context, call_next):
            return [
                tool.model_copy(update={"output_schema": array_schema})
                if tool.name == "count_items"
                else tool
                for tool in await call_next(context)
            ]

    catalog = {
        "inspect_tree": {
            "effect": "RO",
            "category": "SCENE",
            "summary": "Read the tree",
            "args": {"bounds": {"type": "object"}, "order": {"type": "string", "default": "id"}},
        },
        "count_items": {"effect": "RO", "category": "SCENE", "summary": "Count items", "args": {}},
        "maybe_count": {"effect": "RO", "category": "SCENE", "summary": "Count items", "args": {}},
        "rename": {"effect": "RW", "category": "SCENE", "summary": "Rename actor", "args": {}},
    }

    def make_server(compact):
        server = AgentMCP(
            "test-engine",
            catalog=catalog,
            compact=compact,
            middleware=[ArrayResultSchema()],
            schema_hooks=(
                forbid_extra_properties,
                inject_descriptions({"inspect_tree": {"bounds": "Limits for the tree"}}),
            ),
        )

        @server.tool(
            description="Read the tree within explicit bounds.",
            annotations=ToolAnnotations(read_only_hint=True),
            meta={"dev.biome/test": "tree"},
        )
        def inspect_tree(bounds: TreeBounds, order: Literal["id", "name"] = "id") -> TreeResult:
            pytest.fail("Requesting tool help must not execute an engine tool")

        @server.tool()
        def count_items() -> list[int]:
            pytest.fail("Requesting tool help must not execute an engine tool")

        @server.tool(output_schema=nullable_schema)
        def maybe_count() -> dict[str, int] | None:
            pytest.fail("Requesting tool help must not execute an engine tool")

        @server.tool(output_schema=None)
        def rename() -> str:
            pytest.fail("Requesting tool help must not execute an engine tool")

        server.register_agent_tools()
        return server

    async with Client(make_server(compact=False), mode=mode) as direct:
        expected = {
            tool.name: tool.model_dump(mode="json", by_alias=True, exclude_none=True)
            for tool in await direct.list_tools()
        }

    async with Client(make_server(compact=True), mode=mode) as client:
        tools = await client.list_tools()
        assert len(tools) == 4 and {tool.name for tool in tools} == AGENT_TOOLS
        help_schema = next(tool.input_schema for tool in tools if tool.name == "tool_help")
        assert help_schema["properties"]["full"]["default"] is False
        summary = await client.call_tool("tool_help", {"tool": "inspect_tree"})
        assert summary.structured_content is None and len(summary.content) == 1
        assert summary.content[0].text == (
            'inspect_tree(bounds:object, order:string="id") [RO]\nRead the tree'
        )
        cards = {}
        for name in expected:
            result = await client.call_tool("tool_help", {"tool": name, "full": True})
            assert result.structured_content is None and len(result.content) == 1
            assert isinstance(result.content[0], TextContent)
            cards[name] = json.loads(result.content[0].text)

    assert cards == expected
    schema = cards["inspect_tree"]["inputSchema"]
    assert schema["required"] == ["bounds"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["order"]["enum"] == ["id", "name"]
    assert schema["properties"]["bounds"]["description"] == "Limits for the tree"
    nested = schema["properties"]["bounds"]
    assert nested["required"] == ["depth", "roots"]
    assert nested["properties"]["depth"]["maximum"] == 12
    assert nested["properties"]["roots"]["items"]["minLength"] == 1
    assert cards["inspect_tree"]["outputSchema"]["properties"]["count"]["minimum"] == 0
    assert "outputSchema" not in cards["rename"]
    count_schema = cards["count_items"]["outputSchema"]
    maybe_schema = cards["maybe_count"]["outputSchema"]
    if mode == "legacy":
        assert count_schema["x-fastmcp-wrap-result"] is True
        assert count_schema["$defs"] == array_schema["$defs"]
        assert count_schema["properties"]["result"]["items"] == array_schema["items"]
        assert maybe_schema == {**nullable_schema, "type": "object"}
    else:
        assert count_schema == array_schema
        assert maybe_schema == nullable_schema


async def test_full_tool_help_respects_authorization_and_list_filters():
    class HideFromListing(Middleware):
        async def on_list_tools(self, context, call_next):
            return [tool for tool in await call_next(context) if tool.name != "filtered"]

    hidden = ("denied", "disabled", "filtered", "app_only", "unregistered")
    server = AgentMCP(
        "test-engine",
        catalog={
            name: {"effect": "RO", "category": "SCENE", "summary": "Read item", "args": {}}
            for name in hidden
        },
        compact=True,
        middleware=[HideFromListing()],
    )

    def read_item() -> str:
        pytest.fail("Requesting tool help must not execute an engine tool")

    server.tool(read_item, name="denied", auth=lambda _: False)
    server.tool(read_item, name="disabled")
    server.tool(read_item, name="filtered")
    server.tool(read_item, name="app_only", app={"visibility": ["app"]})
    server.tool(read_item, name="outside_catalog")
    server.disable(names={"disabled"})
    server.register_agent_tools()

    async with Client(server) as client:
        listing = await client.call_tool("discover_tools", {})
        assert listing.content[0].text == "No matches"
        for name in (*hidden, "outside_catalog", "tool_help"):
            for full in (False, True):
                result = await client.call_tool(
                    "tool_help", {"tool": name, "full": full}, raise_on_error=False
                )
                assert result.is_error, name
                assert result.structured_content is None


async def test_compact_catalog_respects_request_scopes_across_clients():
    from fastmcp.server.auth import require_scopes
    from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
    from fastmcp.utilities.tests import asgi_server

    calls = []
    server = AgentMCP(
        "scoped-engine",
        catalog={
            name: {"effect": "RO", "category": "SCENE", "summary": summary, "args": {}}
            for name, summary in (
                ("inspect_private", "Inspect private state"),
                ("inspect_public", "Inspect public state"),
            )
        },
        compact=True,
        auth=StaticTokenVerifier(
            {
                "admin-token": {"client_id": "admin", "scopes": ["scene:private"]},
                "guest-token": {"client_id": "guest", "scopes": []},
            },
        ),
    )

    @server.tool(auth=require_scopes("scene:private"))
    def inspect_private() -> str:
        calls.append("private")
        return "private state"

    @server.tool()
    def inspect_public() -> str:
        calls.append("public")
        return "public state"

    server.register_agent_tools()
    async with asgi_server(server) as app:
        # Warm the same server with a privileged request before checking the guest.
        for authorized in (True, False, True):
            token = "admin-token" if authorized else "guest-token"
            async with app.client(auth=token) as client:
                listing = await client.call_tool("discover_tools", {})
                assert "inspect_public RO SCENE" in listing.content[0].text
                assert ("inspect_private RO SCENE" in listing.content[0].text) is authorized
                for full in (False, True):
                    result = await client.call_tool(
                        "tool_help",
                        {"tool": "inspect_private", "full": full},
                        raise_on_error=False,
                    )
                    assert result.is_error is not authorized
                    if not authorized:
                        assert "Inspect private state" not in result.content[0].text

                result = await client.call_tool(
                    "read_game_tool", {"tool": "inspect_private"}, raise_on_error=False
                )
                assert result.is_error is not authorized
                public = await client.call_tool("read_game_tool", {"tool": "inspect_public"})
                assert not public.is_error

    assert calls == ["private", "public", "public", "private", "public"]


async def test_brief_tool_help_uses_callable_arguments_and_defaults():
    catalog = {
        "get_scene_tree": {
            "effect": "RO",
            "category": "SCENE",
            "summary": "Read the tree",
            "args": {"depth": {"type": "integer", "default": 1}, "retired": {"type": "string"}},
        },
    }
    server = AgentMCP("runtime-signature", catalog=catalog, compact=True)

    @server.tool()
    def get_scene_tree(depth: int, format: Literal["text", "json"] = "json", max_nodes: int = 50):
        pytest.fail("Requesting tool help must not execute an engine tool")

    server.register_agent_tools()
    async with Client(server) as client:
        result = await client.call_tool("tool_help", {"tool": "get_scene_tree"})
    assert result.content[0].text == (
        'get_scene_tree(depth:integer, format:string="json", max_nodes:integer=50) [RO]\n'
        "Read the tree"
    )
