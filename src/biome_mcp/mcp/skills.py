"""Serve installed batch guides as native MCP skills, prompts, and resources."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from biome_mcp.mcp._skill_registration import register_skills as register_skills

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


__all__ = ["BATCH_GUIDE", "DEFAULT_BATCH_SKILL", "BatchSkill", "register_skills"]


def __getattr__(name: str) -> Any:
    if name == "register_skills":
        from biome_mcp.mcp._skill_registration import register_skills

        return register_skills
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
