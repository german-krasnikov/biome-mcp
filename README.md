# biome-mcp

Build and test Python tools for MCP, then pass results between related steps in a batch.

## Watch the recorded examples

These requests exercise a small FastMCP tool and the shared batch executor from a local Python example. This library does not install a standalone executable.

**Claude Code** · Five short developer requests and the results observed in real tool runs.

![Replay of five developer requests and their observed results.](docs/assets/claude-code-terminal.svg)

**Claude Desktop-style replay** · An illustrative conversation using the same observed results, not a recorded Desktop or native MCP session.

![Illustrative Claude Desktop conversations showing the same requests and outcomes.](docs/assets/readme-mcp.svg)

**Interactive CLI** · The framework example opens its own shell. The Cocos adapter’s catalog commands run in the ordinary terminal.

![Animated terminal showing the commands and recorded output for five tasks.](docs/assets/readme-cli.svg)

[Read the Claude Code commands and outputs](docs/claude-code.md).

[Read the copyable commands and results](docs/cli-gallery.md) · [Documentation](https://german-krasnikov.github.io/biome-mcp/)

<details>
<summary>How to reproduce the replay</summary>

Ask the questions in the capture page. To reproduce the results from Desktop, use a separately configured fixture connector or attach the recorded evidence. The illustration does not imply a built-in Desktop integration.

</details>

## First result from a terminal

The framework exposes typed tools, validates calls, returns compact results, and runs related commands in batches. Each adapter supplies its own tools and connection to the browser or editor.

This library does not install a standalone CLI. [Cocos MCP](https://github.com/german-krasnikov/biome-cocos-mcp) uses Biome's shared CLI code to publish its own commands. With Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/), try describing a tool from that adapter's checkout.

<details>
<summary>Get the Cocos adapter</summary>

```sh
git clone https://github.com/german-krasnikov/biome-cocos-mcp.git
cd biome-cocos-mcp
```

</details>

From the Cocos adapter checkout:

```sh
uv run --project server --locked --no-dev cocos-mcp describe get_scene_tree
```

```text
get_scene_tree(depth:int=3, format:string="json", root_id:string="", max_nodes:int=1000, include_ids:bool=false) [RO]
Inspect the active scene hierarchy.
```

This reads the adapter's local catalog. It does not open Cocos Creator or inspect a live scene.

## Try a tool in process

After installing the package, run this script. It registers a tool, calls it through a real FastMCP client and prints `12 frames`. The client and server run in the same process, so the example needs no editor, network service or credentials.

<details>
<summary>View the in-process Python example</summary>

```python
import asyncio

from fastmcp import Client
from biome_mcp.mcp.compose import CompactMCP, strip_titles

server = CompactMCP("capture", schema_hooks=[strip_titles])

@server.tool
def frame_count(seconds: int, fps: int = 6) -> str:
    """Calculate how many frames a capture will contain."""
    return f"{seconds * fps} frames"

async def main():
    async with Client(server) as client:
        reply = await client.call_tool("frame_count", {"seconds": 2})
        print(reply.content[0].text)

asyncio.run(main())
```

</details>

To expose this example to a desktop MCP client, replace the final `asyncio.run(main())` with `server.run(transport="stdio")`. Configure the client to launch the Python executable from the installed environment with the script's absolute path as its argument.

## Install from source

Use Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Run these commands from a terminal, then use `uv run python example.py` for the script above.

```sh
git clone https://github.com/german-krasnikov/biome-mcp.git
cd biome-mcp
uv sync
```

For a project consuming this library, pin the Git dependency to the revision tested by that project. The distribution is `biome-mcp`, the import is `biome_mcp`, and the framework pins its compatible FastMCP version in [pyproject.toml](pyproject.toml). Install an adapter if you want a ready-to-run server for a particular application.

## Choose a component

| I want to… | Start here |
|---|---|
| Register tools, trim JSON schemas or serve a compact catalog | [CompactMCP](src/biome_mcp/mcp/compose.py) and [AgentMCP](src/biome_mcp/mcp/agent_surface.py) |
| Share one tool provider with a CLI supporting list, describe, call and batch | [BiomeCLI and ToolProvider](src/biome_mcp/cli/app.py) |
| Pass structured results between named steps in a batch | [Batch executor](src/biome_mcp/batch/executor.py) and [executable examples](tests/batch/test_executor.py) |
| Declare required arguments, effects and capabilities | [CommandDescriptor](src/biome_mcp/models/descriptor.py), [guards](src/biome_mcp/guards.py) and [CommandResult](src/biome_mcp/models/result.py) |
| Share scene, compilation or verification semantics across engines | [Biome editor contracts](https://github.com/german-krasnikov/biome-game-engine-core-mcp) |

For a working application, see [Cocos Creator](https://github.com/german-krasnikov/biome-cocos-mcp) or [libGDX](https://github.com/german-krasnikov/biome-libgdx-mcp). Each adapter documents its own prerequisites, supported commands and installation.

## Develop and verify

```sh
uv sync --extra dev
uv run --extra dev python dsl/generate_surfaces.py check
uv run --extra dev python -m pytest -q
```

The development extra includes the optional Code Mode client used by the integration tests. To change generated models or policies, follow the [DSL build instructions](dsl/README.md). For connected-engine benchmarks, see the [fixture and measurement guide](tests/README.live-engine-efficiency.md). The [architecture notes](AI/architecture.md) describe the adapter boundary, execution behavior and historical measurements.

## License

Licensed under the [MIT License](LICENSE).
