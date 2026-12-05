# Biome MCP architecture

Biome MCP supplies Python components for MCP and CLI adapters. Adapters register their own tools, access an editor or browser and decide which actions are allowed. The [README](../README.md) contains an in-process client and server example. The framework is engine-agnostic, not protocol-agnostic. Its MCP layer uses the FastMCP and MCP SDK types behind the boundary, while the command models and batch parser do not own an editor, browser or transport connection.

## Source map

| Layer | Implementation |
|---|---|
| Command model | [CommandDescriptor](../src/biome_mcp/models/descriptor.py) declares parameters, effects and capabilities. [CommandResult](../src/biome_mcp/models/result.py) carries status, text, data, hints and resource links. |
| Validation | [run_guards](../src/biome_mcp/guards.py) applies the adapter’s configured guards. |
| MCP | [CompactMCP](../src/biome_mcp/mcp/compose.py) transforms schemas. [AgentMCP](../src/biome_mcp/mcp/agent_surface.py) adds compact discovery and invocation. FastMCP owns the MCP transport. |
| CLI | [BiomeCLI](../src/biome_mcp/cli/app.py) uses a ToolProvider. The adapter owns the application connection and registers its server entry point. |
| Batch | The [parser](../src/biome_mcp/batch/parser.py) reads text commands. The [executor](../src/biome_mcp/batch/executor.py) resolves references and calls the supplied handler. |
| App transport | [transport](../src/biome_mcp/transport) provides framing, connection and retry support. Adapters choose policy and interpret native responses. |
| Generation | [biome.project](../biome.project) pins the DSL and declares generated artifacts. See the [generation and validation guide](../dsl/README.md). |

## CLI outcomes, progress and input

The generic CLI maps `CommandResult.status` to a process exit code. OK returns 0, invalid arguments 3, a timeout 5 and cancellation 130. Failed or unknown results use the framework’s [exit-code table](../src/biome_mcp/cli/_constants.py) for recognized `error_code` values, such as 6 for `CONNECTION_LOST`. An arbitrary provider error code does not become an exit code. An unresolved input request or otherwise unmapped failure returns 1. Text completeness is separate from success. An adapter must verify the required evidence before returning OK. A successful read of a background task’s status does not establish that the task succeeded.

`batch` reports steps in input order and propagates the first nonzero result. Dependent operations should verify the prior result and use its actual identifier. Request progress can be passed via `RequestProgressReporter(ctx.report_progress)` to `BatchExecutor(on_progress=...)`. Long-running job storage and cancellation are adapter concerns.

`call TOOL --follow INTERVAL` polls a tool whose provider declares `effect="read"` and implements `call_tool_async`. Failed polls count against the limit, and cancellation, timeout, unknown delivery or a native input request stops automatic retry. A bounded successful observation is not the final task verdict. For native MCP input requests the CLI displays the public identifiers and methods. Continue in an MCP client, which owns continuation state through its transport.

`BatchSkill` and `DEFAULT_BATCH_SKILL` from `biome_mcp.mcp.skills` can be used without starting MCP. At runtime, `register_skills` publishes canonical instructions through a native skill, prompt and resource.

## Facts Injection Pattern

The `biome-game-engine-core-mcp` repository owns editor-domain rules shared
across engines. Its Python package is `biome-editor-core`. For example,
`dsl/contracts.biome` specifies the empty-console sentinel and requires
reference validation to count missing references. Put the shared decision and independent examples in the
game-engine core. Each engine adapter supplies native facts and applies changes
through its editor API. Adapters implementing these interfaces require the
package at install time and inherit from its actual classes.

`biome-mcp` owns reusable MCP and CLI behavior such as dispatch, response
budgets, and transport retries. A rule shared with a browser client can belong
here. When moving a game rule to the core, identify the consumers, run the same
examples through them, and count the places that need an edit when the rule
changes. Compile DSL locally and verify generated artifacts against the source.

See [transport retry](../src/biome_mcp/transport/retry.py) and the [generated circuit breaker policy](../src/biome_mcp/decisions/circuit_breaker_policy.py) for the framework behavior. The [editor contract library](https://github.com/german-krasnikov/biome-game-engine-core-mcp) owns shared rules about scene objects, compilation and verification.

## Protocol and measurement

The supported FastMCP version is pinned in [pyproject.toml](../pyproject.toml). Use the adapter manifest and lockfile to determine its installed version, and check [protocol tests](../tests/mcp) for negotiated behavior rather than inferring it from an upstream roadmap. The in-process tests cover modern discovery, earlier handshake clients, typed outputs, progress, cache metadata and resource links.

In the compact profile, use `discover_tools` to find candidates and `tool_help(tool="…", full=true)` to retrieve a single descriptor as JSON text. Typed direct calls remain available in the full profile. [Code Mode tests](../tests/mcp/test_code_mode.py) validate a direct result against its output schema, pass that result to a second tool and ensure a failed first call stops the chain.

Compare the cost of discovery and a selected descriptor independently of the cost of completing a task. For task-level comparisons, keep the host and model fixed, account for all input and output tokens including failed attempts, and verify engineering results with an independent fixture. Missing usage or zero successes leaves cost per success unknown.

### Historical adapter measurements

The December 4, 2026 audit recorded complete stdio JSON-RPC responses using `o200k_base`. The gates were four compact tools and at least 95% fewer listing tokens. The live trees came from Cocos Creator 3.8.8 and libGDX 1.14.2.

| Adapter | Full → compact catalog | Catalog reduction | Full JSON → compact tree |
|---|---:|---:|---:|
| Cocos | 15,136 → 555 | 96.3% | 760 → 300 |
| libGDX | 17,465 → 556 | 96.8% | 434 → 121 |

After adding `tool_help(full=true)`, compact listings measured 568 and 569 tokens, and the on-demand tree descriptors measured 265 and 367 tokens respectively. The audit checks parity with the full catalog. Run the [live audit](../tests/README.live-engine-efficiency.md) for your version rather than treating those historical counts as fixed.

In one fully measured December 2026 paired playtest with Codex CLI 0.173.0 arm64 and `gpt-6.2-sol`, both tasks (listing direct children and verifying a rename) passed in both profiles. The average was 130,278.5 tokens per success in the full profile and 96,964 in the compact profile. Two earlier series each had a missing usage record, so aggregate cost across all three is unknown.

### Measure in your adapter

[ToolMetrics](../src/biome_mcp/mcp/metrics.py) records tools/list and tools/call counts, errors, cancellations and latency. It does not label with arguments or tool names. Do not double-count native dispatch from a wrapper as another MCP request. [BatchMetrics](../src/biome_mcp/batch/executor.py) estimates request savings from executed steps rather than planned ones. For tree benchmarks, record the scene, depth, scope, limit, field selection and continuation behavior. The [audit guide](../tests/README.live-engine-efficiency.md) documents one repeatable setup.

## Token Efficiency

Strategies for minimising LLM token consumption across MCP tool calls.

### Batch commands with result references

The Batch DSL (`batch/`) lets agents pack multiple tool calls in a single text block:
```
info: get_info
use_info target=$info.name count=$info.id
```
Variable refs (`$step_id.field`) chain results without LLM round-trips.

### Compact catalog in system prompt (progressive discovery)

`await generate_system_prompt(mcp)` (`mcp/catalog.py`) returns `# Tools` (grouped catalog
`ns: tool(p1,p2) | ...`, capped at `max_catalog_chars=800`) with optional batch and
`# Namespaces` hints. Tool schemas stay on the server side.
In the compact engine profile, `discover_tools` searches names, categories and summaries,
`tool_help` describes one signature. Pass `{"tool":"get_scene_tree","full":true}` to read
the selected MCP descriptor, including its input schema and any declared output schema.
`read_game_tool` and `edit_game_tool` dispatch to the typed handler.

For programmatic composition, start the adapter with `serve --profile full`. Install
`fastmcp[code-mode]==4.2.6` in the client environment and wrap the configured
FastMCP `Client` in `fastmcp.experimental.client.code_mode.CodeModeClient`. In its
`execute` script, `await call_tool(...)` returns the unwrapped structured value.
For example, the following script consumes the typed records fixture and returns one value
to the host. [Executable integration test](../tests/mcp/test_code_mode.py)

```python
rows = (await call_tool("records", {"collection": "scores"}))["rows"]
best = rows[0]
for row in rows:
    if row["score"] > best["score"]:
        best = row
return (await call_tool("details", {"key": best["key"]}))["value"]
```

The ordinary Biome server installation serves both clients.
The stdio catalog measurements apply to the compact four-tool profile.

### Cursor pagination (PageSpec / PageResult)

`models/pagination.py`: `PageSpec(limit=50, cursor=None)` decodes an opaque base64 offset cursor.
`PageResult.from_slice(items, offset, limit, total)` returns `items`, `total`, `next_cursor`, `has_more`.
Adapters can use this model when the underlying collection supports offset-based paging.

### SchemaGuard (fail fast on bad args)

`guards.py`: `SchemaGuard` checks args against `descriptor.params` (missing required, primitive type).
On violation it returns `DENY` with `INVALID_ARGUMENTS: ...` and an `elicit_prompt` showing the required signature.
An adapter can install this guard before a call reaches the application.

### CompactMCP schema hooks (truncate_descriptions)

`CompactMCP` applies `SchemaHook` callables to every registered tool schema:
- `strip_titles` — removes redundant `title` keys from JSON Schema properties
- `forbid_extra_properties` — tightens schema, reduces LLM hallucinated args
- `inject_descriptions` / `inject_extras` — adds only needed metadata
Adapters can stack a `truncate_descriptions` hook to cap description length.

### Conditional tool reads

`read_game_tool(etag=True)` returns a validator for the selected representation.
Send it back as `if_none_match`. The server reads current engine state before comparing.
An ordinary read returns the full representation even after another client reads the same data.

For direct `CompactMCP(etag_cache=True)` calls, the project-specific `_meta["dev.biome/etag"]`
identifies a successful single-text result of an explicitly read-only tool without an output
schema. Clients can echo the value in request `_meta["dev.biome/ifNoneMatch"]`.
A match returns `not_modified etag=<tag>`. Writes always execute, and errors, media and
structured results retain their original contract. This changes the earlier opt-in behavior,
which suppressed repeated calls across clients before the handler ran.

### gen_batch_examples() for LLM context injection

`dsl/codegen.py`: `gen_batch_examples(tools)` generates compact batch DSL examples
grouped by namespace with `$step_id.field` variable binding. A host can include examples when it explicitly selects the DSL guide.

### BatchMetrics for KPI tracking

`batch/executor.py`: `BatchMetrics` dataclass tracks per-batch execution KPIs:
`total_steps`, `ok_steps`, `failed_steps`, `skipped_steps`, `retried_steps`.
`round_trips_saved` property returns `max(0, ok_steps + failed_steps - 1)`.
Access via `executor.last_metrics` after `run()`.

### Skills and progress

Cocos and libGDX package their own batch instructions with their Python wheel. The default CLI invocation starts the compact server; `serve --profile full` exposes the typed catalog. `skills` lists installed guides offline and `skills NAME` prints one. Clients with the Skills extension can discover and read the guide through FastMCP. Other clients can read `biome://skills/NAME` or request the `batch_guide` prompt. All three entry points use the same adapter instructions. `generate_system_prompt` includes a guide only when the caller passes `batch=`.

`RequestProgressReporter(ctx.report_progress)` forwards inline batch step counts and status to the active FastMCP request. Durable jobs have a separate lifecycle in FastMCP's optional Tasks extension.

### CommandResult.hint for error recovery

`CommandResult.error("code", "msg", hint="try foo=bar")` — recovery instruction
for the LLM. `SchemaGuard` returns `GuardResult.elicit_prompt` with a template containing the required arguments. It does not construct a `CommandResult`. The adapter can explicitly carry that template into the public error’s `hint`.

### ResourceRef for engine-agnostic resource links

`models/resource_ref.py`: `ResourceRef(uri, name, mime_type)` — engine-agnostic.
Converted to `mcp_types.ResourceLink` at the MCP boundary in adapters.
`CommandResult.resource_links` carries zero or more refs per result.

## Best Practices for Consumers

### Tool Design (for adapter developers)

- **Naming:** Use explicit operation names and follow the adapter’s public-name contract. Group related tools by category for discovery.
- **Params:** Mark only truly required inputs as `required=True`. Prefer typed enum values where supported.
- **Results:** Plain text by default. Measure savings on the adapter fixture. Actionable error messages.
- **Split read/write:** Separate tools compose in batch via `$ref`. Combined tools don't.
- **blast_radius:** 0=single-object, 1=scope, 2+=project. Maps to ToolAnnotations.

### Token Efficiency (for LLM agents)

1. **Use batch DSL** for related commands that can run together. Savings depend on how many steps actually execute.
2. **Use conditional reads** when the caller already holds a previous representation
3. **Load the installed skill on demand** for adapter-specific examples
4. **Stack schema hooks:** `strip_titles` + `forbid_extra_properties` + `truncate_descriptions(80)`
5. **Use `on_error=skip`** for optional operations only when later steps can proceed without the result.
6. **Use `PageSpec`** for large results — `limit=50` by default

### Guard Chain Setup (recommended order)

```python
guards = [
    SchemaGuard(),         # pre-validate args (fastest, catches most errors)
    RequiresGuard(caps),   # check capabilities
    ScopeGuard(namespaces),# restrict namespaces
    # adapter-specific guards (play_mode, compile_errors, etc.)
]
result = await run_guards(guards, descriptor, args)
```

### Error Recovery Pattern

```
LLM calls tool → SchemaGuard DENY with hint → LLM reads hint → corrected call
```
For a descriptor named `rename_object` with required `target` and `name`, the adapter can propagate a template such as `rename_object target=<str> name=<str>`.
Measure recovery with invalid-call rate and requests needed to complete the operation.
