"""Serve installed batch guides as native MCP skills, prompts, and resources."""

from __future__ import annotations

from dataclasses import dataclass

from fastmcp import FastMCP, Skill
from fastmcp.skills.provider import SkillCatalogProvider

BATCH_GUIDE = """\
# Batch DSL — compact command protocol

## Syntax
command_name key=value key2="quoted" key3=true

## Variable binding — reference previous step results
label: command_name key=value
next_cmd target=$label.field

## Reserved args
on_error=skip    # skip this step on failure
on_error=retry   # retry once on failure

## Example
info: scene.inspect path=/Game depth=3
scene.create name=Player parent=$info.path
animator.play clip=idle target=$info.path
"""


@dataclass(frozen=True)
class BatchSkill:
    """One guide shared by the adapter's MCP and CLI entry points."""

    name: str
    description: str
    instructions: str


DEFAULT_BATCH_SKILL = BatchSkill(
    "biome-batch", "Chain engine commands with the Biome batch DSL.", BATCH_GUIDE,
)


def register_skills(
    server: FastMCP,
    *,
    batch: BatchSkill = DEFAULT_BATCH_SKILL,
    catalog_text: str = "",
    namespace_help: dict[str, str] | None = None,
) -> None:
    """Register MCP Prompts and Resources on a server."""
    skill = Skill(name=batch.name, description=batch.description, instructions=batch.instructions)
    server.add_provider(SkillCatalogProvider([skill]))

    _ns_help = namespace_help or {}

    @server.prompt(
        name="batch_guide",
        description=batch.description,
    )
    async def batch_guide() -> str:
        return batch.instructions

    @server.resource(
        uri=f"biome://skills/{batch.name}",
        name=batch.name,
        description=batch.description,
        mime_type="text/markdown",
    )
    async def batch_resource() -> str:
        return batch.instructions

    @server.prompt(
        name="namespace_guide",
        description="Per-namespace tool help",
    )
    async def namespace_guide(namespace: str = "") -> str:
        help_text = _ns_help.get(namespace, "")
        if not help_text:
            avail = ", ".join(sorted(_ns_help)) or "none"
            help_text = f"Namespace '{namespace}' not found. Available: {avail}"
        return help_text

    @server.resource(
        uri="biome://catalog",
        name="Tool catalog",
        description="Compact tool catalog grouped by namespace",
        mime_type="text/plain",
    )
    async def catalog_resource() -> str:
        return catalog_text or "(empty catalog)"
