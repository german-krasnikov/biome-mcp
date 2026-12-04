"""Structured tool calls through FastMCP's direct and sandboxed clients."""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from fastmcp.experimental.client.code_mode import CodeModeClient
from fastmcp.server.middleware import Middleware
from jsonschema import validate
from pydantic import BaseModel, StrictInt

from biome_mcp.mcp.compose import CompactMCP


class Record(BaseModel):
    key: int
    score: int


class Records(BaseModel):
    rows: list[Record]


class Details(BaseModel):
    value: int


@pytest.fixture
def typed_tools():
    calls = []

    class RecordCalls(Middleware):
        async def on_call_tool(self, context, call_next):
            calls.append((context.message.name, context.message.arguments))
            return await call_next(context)

    server = CompactMCP("typed-tools", middleware=[RecordCalls()])

    @server.tool()
    def records(collection: str) -> Records:
        if collection != "scores":
            raise ToolError("unknown collection")
        return Records(rows=[Record(key=7, score=4), Record(key=23, score=9)])

    @server.tool()
    def details(key: StrictInt) -> Details:
        return Details(value=key * 2)

    return server, calls


async def test_direct_client_delivers_schema_and_structured_results(typed_tools):
    server, calls = typed_tools
    async with Client(server) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        assert set(tools) == {"records", "details"}
        assert tools["details"].input_schema["properties"]["key"]["type"] == "integer"
        assert tools["details"].input_schema["required"] == ["key"]

        records = await client.call_tool("records", {"collection": "scores"})
        records_schema = tools["records"].output_schema
        assert records_schema is not None
        assert records_schema["properties"]["rows"]["type"] == "array"
        validate(records.structured_content, records_schema)
        assert records.structured_content == {
            "rows": [{"key": 7, "score": 4}, {"key": 23, "score": 9}],
        }

        best = max(records.structured_content["rows"], key=lambda row: row["score"])
        details = await client.call_tool("details", {"key": best["key"]})
        details_schema = tools["details"].output_schema
        assert details_schema is not None
        assert details_schema["properties"]["value"]["type"] == "integer"
        validate(details.structured_content, details_schema)
        assert details.structured_content == {"value": 46}

    assert calls == [("records", {"collection": "scores"}), ("details", {"key": 23})]


async def test_code_mode_passes_structured_result_to_dependent_tool(typed_tools):
    server, calls = typed_tools
    code = """rows = (await call_tool("records", {"collection": "scores"}))["rows"]
best = rows[0]
for row in rows:
    if row["score"] > best["score"]:
        best = row
return (await call_tool("details", {"key": best["key"]}))["value"]"""

    async with CodeModeClient(Client(server)) as client:
        assert {tool.name for tool in await client.list_tools()} == {
            "search", "get_schema", "execute",
        }
        result = await client.call_tool("execute", {"code": code})

    assert result.content[0].text == "46"
    assert calls == [("records", {"collection": "scores"}), ("details", {"key": 23})]


async def test_clients_surface_tool_errors_and_abort_composition(typed_tools):
    server, calls = typed_tools
    async with Client(server) as client:
        result = await client.call_tool(
            "records", {"collection": "missing"}, raise_on_error=False,
        )
        assert result.is_error
        assert result.content[0].text == "unknown collection"
        with pytest.raises(ToolError, match="valid integer"):
            await client.call_tool("details", {"key": "23"})

    calls.clear()
    code = """rows = (await call_tool("records", {"collection": "missing"}))["rows"]
return await call_tool("details", {"key": rows[0]["key"]})"""
    async with CodeModeClient(Client(server)) as client:
        with pytest.raises(ToolError, match=r"call_tool\('records'\) failed: unknown collection"):
            await client.call_tool("execute", {"code": code})
        assert calls == [("records", {"collection": "missing"})]

        invalid_key = 'return await call_tool("details", {"key": "23"})'
        result = await client.call_tool(
            "execute", {"code": invalid_key}, raise_on_error=False,
        )
        assert result.is_error
        assert "call_tool('details') failed" in result.content[0].text
        assert "valid integer" in result.content[0].text
        assert calls[-1] == ("details", {"key": "23"})
