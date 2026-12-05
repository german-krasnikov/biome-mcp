"""Client-visible tool lookup and execution failures for the negotiated protocol."""

import pytest
from fastmcp import Client
from fastmcp.exceptions import MCPError
from mcp_types import INVALID_PARAMS

from biome_mcp.mcp.compose import CompactMCP


@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
async def test_unknown_tool_on_the_wire(mode):
    server = CompactMCP("lookup")

    @server.tool
    def double(value: int) -> int:
        return 2 * value

    async with Client(server, mode=mode) as client:
        malformed = await client.call_tool("double", {"value": "zero"}, raise_on_error=False)
        assert malformed.is_error
        if mode == "legacy":
            assert client.protocol_version == "2025-11-25"
            with pytest.raises(MCPError) as error:
                await client.call_tool("missing", {}, raise_on_error=False)
            assert error.value.error.code == INVALID_PARAMS
            assert "missing" in error.value.error.message
        else:
            assert (await client.call_tool("missing", {}, raise_on_error=False)).is_error
