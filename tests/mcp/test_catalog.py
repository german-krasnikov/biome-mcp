"""generate_system_prompt tests — Feature 1."""

from __future__ import annotations

from biome_mcp.mcp.catalog import generate_system_prompt
from biome_mcp.mcp.compose import CompactMCP
from biome_mcp.mcp.skills import DEFAULT_BATCH_SKILL


def _server(*tool_fns) -> CompactMCP:
    s = CompactMCP("test")
    for fn in tool_fns:
        s.add_tool(fn)
    return s


# S1: empty server → non-empty string with # Tools section
async def test_system_prompt_has_tools_section():
    s = _server()
    out = await generate_system_prompt(s)
    assert "# Tools" in out
    assert len(out) > 0


# S2: tools registered → catalog lines appear, grouped by namespace
async def test_system_prompt_contains_catalog():
    def scene_list(path: str) -> str:
        return path

    def scene_find(name: str) -> str:
        return name

    s = _server(scene_list, scene_find)
    out = await generate_system_prompt(s)
    assert "scene:" in out
    assert "scene_list" in out
    assert "scene_find" in out


# S3: namespace_help provided → # Namespaces section appended
async def test_system_prompt_namespace_section():
    s = _server()
    out = await generate_system_prompt(s, namespace_help={"scene": "Manage scene objects."})
    assert "# Namespaces" in out
    assert "scene: Manage scene objects." in out


# S4: max_catalog_chars=20 → catalog section truncated, rest intact
async def test_system_prompt_catalog_truncated():
    def scene_list(path: str, depth: int) -> str:
        return path

    def asset_import(url: str) -> str:
        return url

    s = _server(scene_list, asset_import)
    out = await generate_system_prompt(s, max_catalog_chars=20)
    # Still has sections
    assert "# Tools" in out
    assert "# Batch DSL" not in out
    # Catalog content is truncated
    tools_line = out.removeprefix("# Tools").strip()
    assert len(tools_line) <= 20


# S5: BATCH_GUIDE text appears verbatim in output
async def test_system_prompt_contains_batch_guide():
    s = _server()
    out = await generate_system_prompt(s, batch=DEFAULT_BATCH_SKILL)
    # Key phrases from BATCH_GUIDE present
    assert "command_name key=value" in out
    assert "on_error=skip" in out
