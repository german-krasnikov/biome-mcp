"""MCP Skills layer — register Prompts and Resources for LLM context."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.types import GetPromptResult, PromptMessage, TextContent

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


def register_skills(
    server: MCPServer,
    *,
    catalog_text: str = "",
    namespace_help: dict[str, str] | None = None,
) -> None:
    """Register MCP Prompts and Resources on a server."""
    _ns_help = namespace_help or {}

    @server.prompt(
        name="batch_guide",
        description="Batch DSL syntax guide with variable binding examples",
    )
    async def batch_guide() -> GetPromptResult:
        return GetPromptResult(
            description="Batch DSL guide",
            messages=[PromptMessage(
                role="user",
                content=TextContent(type="text", text=BATCH_GUIDE),
            )],
        )

    @server.prompt(
        name="namespace_guide",
        description="Per-namespace tool help",
    )
    async def namespace_guide(namespace: str = "") -> GetPromptResult:
        help_text = _ns_help.get(namespace, "")
        if not help_text:
            avail = ", ".join(sorted(_ns_help)) or "none"
            help_text = f"Namespace '{namespace}' not found. Available: {avail}"
        return GetPromptResult(
            description=f"Tools in {namespace}",
            messages=[PromptMessage(
                role="user",
                content=TextContent(type="text", text=help_text),
            )],
        )

    @server.resource(
        uri="biome://catalog",
        name="Tool catalog",
        description="Compact tool catalog grouped by namespace",
        mime_type="text/plain",
    )
    async def catalog_resource() -> str:
        return catalog_text or "(empty catalog)"
