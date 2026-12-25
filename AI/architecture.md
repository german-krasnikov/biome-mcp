# Architecture

Paths without a top directory are under `src/biome_mcp/`.

## Processes and transports

```text
AI client ──stdio, http or sse──▶ adapter process: FastMCP, CompactMCP or AgentMCP server
terminal ──argv──▶ BiomeCLI ──MCPToolProvider──▶ the same server object, called in-process
terminal ──argv──▶ engine_cli ──AgentMCP.invoke──▶ a server built around the adapter's bridge
adapter bridge ──framed TCP──▶ editor or game
```

The library installs no executable. The adapter declares its own command and starts its server.
A terminal call needs no running MCP server.

There are two command lines. Do not mix up their syntax or features.

| | `BiomeCLI` (`cli/app.py`) | `engine_cli` (`cli/engine.py`) |
|---|---|---|
| Server | Any `FastMCP` server through `MCPToolProvider`, or your own `ToolProvider` | `AgentMCP` with a catalog |
| Arguments | `key=value` | One JSON object, or `-` for stdin |
| Commands | `help`, `list`, `describe`, `call`, `batch`, `shell`, `serve` | `serve` (`--profile compact` or `full`), `doctor`, `list`, `describe`, `call`, `tree`, and `skills` when given a guide |
| No arguments | Runs the `serve=` callback, else prints help | Starts the compact server on stdio |

The public Cocos and libGDX adapters use `engine_cli`.

## Path of one request

### MCP call

1. FastMCP receives the call. On `CompactMCP`, `ToolLookupErrors` (`mcp/protocol_errors.py`) answers an unknown tool with invalid-params for older protocol versions.
2. `CompactMCP.call_tool` (`mcp/compose.py`) drops unknown arguments, or rejects them with `reject_unknown_args=True`.
3. FastMCP validates the types and runs the function.
4. With `etag_cache=True`, `CompactMCP` tags the reply, or replaces it with `not_modified etag=<tag>`.

A plain `FastMCP` server does only step 3, plus its own argument checks.

The direct ETag (`_meta["dev.biome/etag"]`, sent back as `dev.biome/ifNoneMatch`) needs a read-only tool with one text block and no output schema.
FastMCP infers a schema even for `-> str`, so declare `output_schema=None`.

### Compact read

With `compact=True`, `AgentMCP` (`mcp/agent_surface.py`) lists four tools: `discover_tools`, `tool_help`, `read_game_tool`, `edit_game_tool`.
The other tools stay callable by name.

1. `read_game_tool` calls `invoke`, which checks the catalog entry, its effect and `limit` (1 to 1000).
2. For `get_scene_tree` and `get_world_tree`, text reads get defaults, also inside `execute_batch` rows (`mcp/agent_tree.py`).
3. `invoke` calls the typed tool.
4. It returns the reply unchanged on an error, on result metadata, on non-text content or without structured content.
   FastMCP adds metadata when it wraps a `str`, number or list result.
5. For an object result it selects `fields`, renders compact text or JSON, and handles `etag` and `if_none_match`. Text output is cut at 16,000 bytes.

`get_scene_tree` and `get_world_tree` are recognised by name. What an adapter supports is read from parameter names: `format`, `max_nodes`, `include_ids`, `root_id`, `depth`, `children_only` and `cursor`.
Child pages can also use `get_node_children`, with `page_size` and `node_uuid` or `path`.
Results may carry `tree_limits` (`reasons`, `resume_roots`, `root_id`, `depth`, `max_nodes`) and `next_cursor`. `tests/mcp/test_agent_surface.py` shows the shapes.

`edit_game_tool` has no `fields` or ETag parameters. Over MCP they are silently dropped, unless `reject_unknown_args=True`, and the write runs.
`invoke(write=True)` rejects them; `engine_cli call` gets that error. `tool_help` with `full=true` returns one full MCP descriptor.

The catalog is `{name: {"summary", "category", "effect", "args"}}`. `"RO"` marks a read. Each entry in `args` has a `type` and an optional `default`.
Call `register_agent_tools()` after you build the server.

### CLI call (`BiomeCLI`)

Effects come from FastMCP annotations: `readOnlyHint` gives `read`, otherwise `destructiveHint` gives `delete`, and other annotated tools are `write`.
A tool without annotations has no effect. Both `list --effect` filters show it, and `--follow` refuses it.

1. `BiomeCLI.dispatch_one` picks a subcommand. An unknown first word is a namespace listing or an implicit `call`.
2. The `call` handler (`cli/handlers.py`) finds the tool, or suggests a close name and exits 2.
3. `parse_kv` (`cli/generic.py`) guesses the types. `validate_required` exits 3 on a missing argument. `--dry-run` stops here.
4. `MCPToolProvider.call_tool_sync` (`cli/provider.py`) asks the circuit breaker, if one was passed.
5. It calls `server.call_tool`, then the post hooks, and returns a `CommandResult`.
6. The CLI prints `text` and maps the status to an exit code.

Post hooks (`register_post` in `hooks.py`) live in a global registry. They run on this path only, not for MCP clients.
The CLI prints neither `hint` nor `resource_links`, and the library converts neither for MCP.

### Batch from Python

`parse_batch` accepts up to 65,536 bytes and 128 commands. `BatchExecutor.run` (`batch/executor.py`) resolves references, awaits your handler for each step and records its `CommandResult`.

A line is `label: name key=value`. Without a label the step is `s1`, `s2` and so on. `#` starts a comment line.
`$label` is the earlier step's `data`. `$label.field` is one top-level key of it. `on_error=skip` or `on_error=retry` applies to one step.

The handler must set `data`. This one does, for a FastMCP server:

```python
from fastmcp import Client

from biome_mcp.batch.executor import BatchExecutor
from biome_mcp.batch.parser import parse_batch
from biome_mcp.models.result import CommandResult


async def run_script(server, script):
    async with Client(server) as client:

        async def handler(name, args):
            reply = await client.call_tool(name, args)
            return CommandResult.ok(reply.content[0].text, data=reply.structured_content)

        return await BatchExecutor(handler).run(parse_batch(script))
```

A number, `str` or list result arrives as `{"result": …}`, so write `$a.result`. The example assumes that every tool returns content; a tool that returns `None` does not.
A failed call raises here. Use `raise_on_error=False` and return `CommandResult.error` if `on_error` must apply.

## Module map

| Path | Owns |
|---|---|
| `models/descriptor.py`, `models/result.py` | `CommandDescriptor`, `ParamSpec`, `CommandResult`, `CommandStatus` |
| `models/pagination.py`, `models/resource_ref.py` | `PageSpec`, `PageResult`, `ResourceRef`. No framework code paginates for you |
| `guards.py` | `RequiresGuard`, `ScopeGuard`, `SchemaGuard`, `run_guards` |
| `errors.py` | `ErrorCode`, `BiomeError` |
| `mcp/compose.py` | `CompactMCP`, schema hooks, `descriptor_to_annotations` |
| `mcp/agent_surface.py`, `mcp/agent_catalog.py`, `mcp/agent_tree.py` | Compact catalog, dispatch and text rendering; tree read defaults (`mcp/agent_tree.py`) |
| `mcp/catalog.py` | `generate_system_prompt`. By default it cuts the catalog at 800 characters, possibly inside a name |
| `mcp/skills.py`, `mcp/_skill_registration.py` | Batch guide, `register_skills` |
| `mcp/metrics.py`, `mcp/task_bridge.py`, `mcp/server.py` | `ToolMetrics`, `RequestProgressReporter`, `run_server` |
| `mcp/cache.py` | `ETagStore` |
| `cli/app.py`, `cli/provider.py` | `BiomeCLI`, `ToolProvider`, `MCPToolProvider` |
| `cli/handlers.py`, `cli/batch_handler.py`, `cli/formatters.py`, `cli/shell.py` | Built-in subcommands |
| `cli/follow.py`, `cli/follow_handler.py`, `cli/follow_policy.py` | `call --follow` |
| `cli/resolver.py`, `cli/discovery.py`, `cli/ports.py` | Finding a running application |
| `cli/app_profile.py`, `cli/app_config.py`, `cli/env_vars.py`, `cli/connection.py` | Adapter identity, settings, `ConnectionSpec` |
| `cli/_constants.py`, `cli/generic.py` | Exit codes and help texts; `parse_kv` |
| `batch/` | Lexer, parser, executor, `BatchMetrics` |
| `transport/` | Framing, `TcpSession`, `SendPipelineMixin`, `HeartbeatMixin`, `CommandLedger`, port files |
| `lockfile.py`, `server_control.py` | Lockfiles, listing and stopping server processes |
| `circuit_breaker.py`, `degrade.py`, `hooks.py` | Failure handling and post hooks |
| `metrics.py` | `MetricsCollector` |
| `schema_registry.py`, `record_runtime.py` | Stored schemas for `describe`; helpers for generated wire records |
| `src/biome_mcp/dsl/` | Python SDK for `TOOL` blocks, module surfaces and content locks |

Two names exist twice:

- `CommandStatus`: `biome_mcp.CommandStatus` is the transport ledger state. `biome_mcp.models.result.CommandStatus` is the outcome of a call.
- `write_port_file` and `remove_port_file`: `cli/ports.py` takes an `AppProfile`, `transport/port_file.py` takes a directory.

`CommandDescriptor` is a second tool model beside FastMCP tools. `CompactMCP` and `BiomeCLI` never read it.
Guards and the DSL code generator use it. `descriptor_to_annotations` turns it into MCP hints: a write with `blast_radius` above 0 is destructive; any command above 1 is open-world.
`ParamSpec.required` defaults to true, while a DSL `PARAM` is optional unless marked `REQUIRED`.

## Invariants

| Rule | Test |
|---|---|
| Compact mode lists four tools and refuses a write through `read_game_tool` | `tests/mcp/test_agent_surface.py::test_progressive_discovery_and_checked_dispatch` |
| The CLI calls the server's own tools, with its errors and effects | `tests/cli/test_provider.py::test_native_fastmcp_cli_preserves_text_effect_and_call_errors` |
| `--follow` checks that a tool is read-only before the first call | `tests/cli/test_follow_routing.py::test_follow_checks_routing_before_invoking` |
| A native input request is not replayed and its continuation state is not printed | `tests/cli/test_provider.py::test_native_pending_input_survives_cli_routes_without_replay` |
| CLI `batch` runs each step once and exits with the first nonzero code | `tests/cli/test_call_batch.py::test_batch_keeps_first_nonzero_exit_and_does_not_repeat_unknown_delivery` |
| A reference to a missing step raises | `tests/batch/test_executor.py::test_ref_to_missing_step_raises` |
| `not_modified` needs the matching tag from the client | `tests/mcp/test_fastmcp_integration.py::test_conditional_plain_reads_require_a_matching_client_validator` |
| `stop_server` never signals itself or its parent | `tests/test_server_control.py::test_stop_server_never_signals_self`, `test_stop_server_never_signals_parent` |
| Two `TOOL` names that map to one Python constant raise | `tests/dsl/test_codegen.py::test_descriptor_codegen_rejects_python_symbol_collision` |
| Generated headers match their DSL sources | `tests/dsl/test_generated_freshness.py`, `tests/dsl/test_surfaces_freshness.py` |
| Names exported in `dsl/surfaces/*.module-surface` (framing, lockfile) are public: adapter bridges re-export them | `tests/dsl/test_surfaces_freshness.py::test_declared_symbols_exist` |
| A sent command is resent only if `_is_retry_safe` allows it | No test. See `transport/send_pipeline.py` |

## Failure behaviour

### `BiomeCLI` exit codes

| Code | Meaning |
|---:|---|
| 0 | OK |
| 1 | Failure without a mapped code, pending input, `serve` without a callback |
| 2 | Unknown tool, or a usage error from the option parser |
| 3 | Invalid arguments or batch script |
| 4 | `permission_denied` |
| 5 | Timeout |
| 6 | `connection_lost`, including an open circuit |
| 130 | Cancelled or interrupted |

`MCPToolProvider` turns an exception raised inside a tool into exit 1, except FastMCP's `ValidationError` (exit 3). A provider of your own can return the other codes.
`engine_cli` does not use this table: errors exit 1, usage errors 2.

### Retries

- `--follow` takes an interval such as `10s` or `2m`, clamped to 0 to 3600 s. `--max-polls` bounds the run. Nothing is retried by default. `FollowPolicy.max_retries` retries only a generic failure (exit 1).
- A `--follow` run ends when the reply text is JSON with `status` `done`, `complete` or `finished` (`FollowPolicy.is_done`), at `--max-polls`, on a failed poll that is not retried, or on interrupt. Without `--max-polls` any other successful reply polls forever.
- `BatchExecutor` stops at the first failure unless built with `on_error=OnError.CONTINUE`. `on_error=retry` runs the step a second time even if it writes.
- A bad reference or a handler exception leaves `run()` as an exception. Earlier results are lost and `last_metrics` is not set.
- `SendPipelineMixin` sends one command at a time. A reply with the wrong `id` closes the connection and raises. Cancelling `send` closes it too.
- `TcpSession.call` reconnects once and resends, whatever the command does. Use it for reads only.
- When `spec.protocol` is `"tcp"`, `--follow` opens a `TcpSession`. It does not call it; your tool reaches it with `get_active_session()`.

### Guarding the connection

- `CircuitBreaker` is optional (`MCPToolProvider(circuit_breaker=...)`). By default it opens after 3 failures and tries again after 15 s.
- `HeartbeatMixin` pings every 15 s by default. It closes the connection after three ping timeouts in a row or any other ping error. While disconnected it marks the bridge failed after 30 s, with a hard deadline of 150 s. The bridge resets those two timers.
- A post hook or a `degrade` step that raises is skipped. A hook is logged. `BIOME_MCP_DEGRADE_DISABLED=1` lets `degrade` raise.

## Wire and discovery formats

- Frame: 4-byte big-endian length, then 1 to 10,000,000 bytes (`transport/framing.py`).
- Command: `{"id", "cmd", "args", "op_id"}`. The reply repeats `id`. `CommandLedger` keeps an `op_id` for 300 s.
- Lockfile: `server-<port>-<pid>.lock`. Port file: `<port>.port`, with the PID and an optional project path.
- `ConnectionResolver.resolve`, which the adapter calls, tries in order: port flag, `BIOME_<APP>_PORT` (or an alias), `cli-config.json`, port file (longest project match, else newest), lockfile, default port.

`BIOME_MCP_METRICS_SINK` names a JSONL file for `MetricsCollector` events.

## Extension points

| To | Use |
|---|---|
| Add a tool | `@server.tool` on any FastMCP server |
| Change tool schemas | `schema_hooks=` or `apply_schema_hooks`, hooks in `mcp/compose.py` |
| Use a different tool source in the CLI | The `ToolProvider` protocol |
| Add or replace a subcommand in one adapter | `BiomeCLI.add` |
| Add a built-in `BiomeCLI` subcommand | A handler in `cli/handlers.py`, its export in `cli/generic.py`, `_register_builtins` (`cli/app.py`), `BUILTIN_DESCS` and `BUILTIN_USAGE` (`cli/_constants.py`) |
| Add an error code | `errors.py`, `dsl/models/error-code.data-contract`, `EXIT_MAP` (`cli/_constants.py`), `MCPToolProvider._cb_fail` |
| Ship an adapter CLI | `engine_cli(create_server, bridge_type, catalog, batch_skill=)`. `create_server(bridge=None, compact=...)` returns an `AgentMCP`. `bridge_type()` has async `probe_status()` and `disconnect()`; `doctor` succeeds when `state` is `"Up"` |
| Change completion or output of `--follow` | `FollowPolicy` |
| Run batches | `BatchExecutor(handler, on_error=, on_progress=)`, `RequestProgressReporter` |
| Check a call first | A `GuardProvider`, run with `run_guards` |
| Rewrite CLI output for one tool | `register_post` |
| Publish the batch guide | `register_skills(server, batch=, namespace_provider=)` |
| Describe your application | `AppProfile` |
| Build an editor bridge | `SendPipelineMixin` and `HeartbeatMixin`; their docstrings list what to set. `HeartbeatMixin` also calls `close()`, which its docstring omits. With both, `_reconnect` needs an optional `fire_callbacks` argument |
| Count requests | `server.add_middleware(ToolMetrics(collector))` |

## What belongs where

- Here: dispatch, compact discovery, batch, CLI and transport parts that any adapter can use.
- Shared editor rules: [biome-game-engine-core-mcp](https://github.com/german-krasnikov/biome-game-engine-core-mcp), package `biome-editor-core`.
- Native access, launch commands and permissions: the adapter.

Adapters do not all take this library the same way. Check the adapter's `server/pyproject.toml`.

- Unity, Cocos and libGDX pin a `biome-editor-core` commit, which pins a commit of this library. A change reaches them after both pins move.
- Godot and Unreal declare `biome-mcp>=0.1.0` with a local path source.
