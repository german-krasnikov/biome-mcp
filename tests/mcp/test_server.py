"""Multi-mode server runner tests."""

from __future__ import annotations

import pytest

from biome_mcp.mcp.server import run_server


@pytest.mark.asyncio
async def test_run_server_rejects_unknown_mode():
    with pytest.raises(ValueError, match="unknown server mode"):
        await run_server(None, mode="websocket")  # type: ignore[arg-type]
