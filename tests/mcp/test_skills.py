"""MCP Skills layer — Prompts and Resources tests."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer

from biome_mcp.mcp.skills import register_skills


@pytest.fixture
def server():
    return MCPServer("test-server")


def test_register_skills_adds_prompts(server):
    register_skills(server, catalog_text="scene: inspect(path)")
    prompts = server._prompt_manager._prompts
    assert "batch_guide" in prompts
    assert "namespace_guide" in prompts


def test_register_skills_adds_resources(server):
    register_skills(server, catalog_text="scene: inspect(path)")
    resources = server._resource_manager._resources
    assert any("biome://catalog" in str(k) for k in resources)


@pytest.mark.anyio
async def test_batch_guide_prompt_returns_content(server):
    register_skills(server, catalog_text="test catalog")
    result = await server.get_prompt("batch_guide")
    assert result.messages
    text = result.messages[0].content.text
    assert "$" in text  # contains variable binding example
    assert "batch" in text.lower() or "step" in text.lower()


@pytest.mark.anyio
async def test_namespace_guide_prompt(server):
    tools_help = {"scene": "scene.inspect: Inspect hierarchy\nscene.create: Create object"}
    register_skills(server, catalog_text="", namespace_help=tools_help)
    result = await server.get_prompt("namespace_guide", {"namespace": "scene"})
    assert result.messages
    assert "scene.inspect" in result.messages[0].content.text


@pytest.mark.anyio
async def test_namespace_guide_unknown_namespace(server):
    register_skills(server, catalog_text="")
    result = await server.get_prompt("namespace_guide", {"namespace": "unknown"})
    assert "not found" in result.messages[0].content.text.lower() or \
           "unknown" in result.messages[0].content.text.lower()


@pytest.mark.anyio
async def test_catalog_resource_readable(server):
    register_skills(server, catalog_text="scene: inspect | animator: play")
    result = await server.read_resource("biome://catalog")
    contents = list(result)
    assert len(contents) >= 1
    assert "scene" in contents[0].content


def test_register_skills_without_catalog(server):
    """Skills register even with empty catalog."""
    register_skills(server, catalog_text="")
    prompts = server._prompt_manager._prompts
    assert "batch_guide" in prompts
