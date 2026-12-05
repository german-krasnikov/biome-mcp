"""Standard prompt and resource access for installed skill guides."""

import pytest
from fastmcp import Client, FastMCP

from biome_mcp.mcp.skills import BatchSkill, register_skills


@pytest.mark.asyncio
async def test_batch_guide_is_available_without_skills_extension():
    server = FastMCP("test-server")
    batch = BatchSkill("engine-batch", "Batch commands for the engine.", "# Guide\n")
    register_skills(
        server, batch=batch, catalog_text="scene: inspect",
        namespace_help={"scene": "scene.inspect: Inspect hierarchy"},
    )
    async with Client(server, mode="legacy") as client:
        assert {prompt.name for prompt in await client.list_prompts()} == {
            "batch_guide", "namespace_guide",
        }
        guide = await client.get_prompt("batch_guide")
        assert guide.messages[0].content.text == batch.instructions
        resources = {str(resource.uri) for resource in await client.list_resources()}
        assert {"biome://catalog", "biome://skills/engine-batch"} <= resources
        contents = await client.read_resource("biome://skills/engine-batch")
        assert contents[0].text == batch.instructions
        assert (await client.read_resource("biome://catalog"))[0].text == "scene: inspect"
        result = await client.get_prompt("namespace_guide", {"namespace": "scene"})
        assert result.messages[0].content.text == "scene.inspect: Inspect hierarchy"
        missing = await client.get_prompt("namespace_guide", {"namespace": "unknown"})
        assert "Available: scene" in missing.messages[0].content.text


@pytest.mark.asyncio
async def test_catalog_and_namespace_use_current_request_guides():
    server = FastMCP("request guides")
    visible = {"Scene": "inspect scene"}

    async def current(ctx):
        assert ctx.fastmcp is server
        return dict(visible)

    register_skills(server, namespace_provider=current)
    async with Client(server, mode="legacy") as client:
        assert (await client.read_resource("biome://catalog"))[0].text == "Scene\ninspect scene"
        visible.clear()
        missing = await client.get_prompt("namespace_guide", {"namespace": "Scene"})
        assert missing.messages[0].content.text.endswith("Available: none")
        assert (await client.read_resource("biome://catalog"))[0].text == "(empty catalog)"
