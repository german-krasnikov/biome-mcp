# Tool surfaces

## Register a tool

[`CompactMCP`](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/mcp/compose.py) is a FastMCP server with schema transformations. Start here for named tools with typed arguments. [`AgentMCP`](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/mcp/agent_surface.py) adds compact discovery. Applications choose which tools and which profile to expose. By default, `CompactMCP` drops arguments it does not know. Set `reject_unknown_args=True` to reject them, as a plain `FastMCP` server does.

| Client goal | Compact tool |
|---|---|
| Find tools by name or domain | `discover_tools` |
| Inspect a tool's signature or ask for its full descriptor | `tool_help` |
| Call an advertised read operation | `read_game_tool` |
| Call an advertised edit operation | `edit_game_tool` |

Clients that need every native typed schema can use an adapter’s full profile when offered. In the compact profile, request `tool_help` with `full=true` to retrieve a single descriptor.

## Share a CLI and batch runner

[`BiomeCLI`](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/cli/app.py) accepts a `ToolProvider`. The provider supplies descriptors, calls tools, selects connection behavior and owns application-specific output. The shared CLI handles list, describe, call and batch. Its `batch` command runs each line as a separate call. It does not resolve references, and it continues after a failed step. `call --dry-run` prints the arguments without checking their types.

`MCPToolProvider` calls a FastMCP server in process, without an MCP session or the server's `lifespan`. Tools that need either work over MCP but fail in the terminal.

To pass results between steps, use the Python [`BatchExecutor`](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/batch/executor.py) with a handler you write. It runs steps in order, resolves references to earlier named results and stops at the first failure by default. The handler must return each step's value as `data` in its [`CommandResult`](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/models/result.py). Use the [executor tests](https://github.com/german-krasnikov/biome-mcp/blob/master/tests/batch/test_executor.py) as executable examples.

A command's textual output and process status are separate. Return a typed result and verify the evidence needed to declare success before returning OK. If `BatchExecutor` stops early, inspect its step results before deciding whether to repeat a mutation.

An adapter can also declare required arguments, effects and capabilities with [`CommandDescriptor`](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/models/descriptor.py) and check them with [guards](https://github.com/german-krasnikov/biome-mcp/blob/master/src/biome_mcp/guards.py). The library does not run guards on its own.
