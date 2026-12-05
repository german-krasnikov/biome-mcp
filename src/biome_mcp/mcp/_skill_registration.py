"""Register transport-facing tools for installed skill guides."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastmcp import Context, FastMCP, Skill
from fastmcp.skills.provider import SkillCatalogProvider

from biome_mcp.mcp.skills import DEFAULT_BATCH_SKILL, BatchSkill


def register_skills(
    server: FastMCP,
    *,
    batch: BatchSkill = DEFAULT_BATCH_SKILL,
    catalog_text: str = "",
    namespace_help: dict[str, str] | None = None,
    namespace_provider: Callable[[Context], Awaitable[dict[str, str]]] | None = None,
) -> None:
    """Serve batch instructions and either static or request-scoped namespace guides."""
    skill = Skill(name=batch.name, description=batch.description, instructions=batch.instructions)
    server.add_provider(SkillCatalogProvider([skill]))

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
    async def namespace_guide(ctx: Context, namespace: str = "") -> str:
        groups = namespace_help or {}
        if namespace_provider is not None:
            groups = await namespace_provider(ctx)
        help_text = groups.get(namespace, "")
        if not help_text:
            avail = ", ".join(sorted(groups)) or "none"
            help_text = f"Namespace '{namespace}' not found. Available: {avail}"
        return help_text

    @server.resource(
        uri="biome://catalog",
        name="Tool catalog",
        description="Compact tool catalog grouped by namespace",
        mime_type="text/plain",
    )
    async def catalog_resource(ctx: Context) -> str:
        if namespace_provider is None:
            return catalog_text or "(empty catalog)"
        groups = await namespace_provider(ctx)
        sections = (f"{name}\n{groups[name]}" for name in sorted(groups))
        return "\n\n".join(sections) or "(empty catalog)"
