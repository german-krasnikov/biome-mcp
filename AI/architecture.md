# Architecture: biome-mcp

## Overview

biome-mcp — общий MCP/CLI фреймворк, извлечённый из unity-biome-mcp (~46K строк) и biome-browser-mcp (~16K строк). Устраняет ~13,500 строк дублирования между 3 проектами.

## Core Concept

Одна команда проходит одинаковые validation, policies и formatting через MCP, CLI и batch.

```
MCP adapter ──┐
CLI adapter ──┤── Executor ──→ Guard chain ──→ Handler ──→ Renderer
Batch entry ──┘       │
                 Registry (CommandDescriptor)
                 Policies (DSL-generated decisions)
```

## Package Structure

```
src/biome_mcp/
├── __init__.py              # version
├── errors.py                # ErrorCode enum + BiomeError (from Unity, fuller taxonomy)
├── models/
│   ├── descriptor.py        # CommandDescriptor — engine-agnostic tool contract
│   ├── result.py            # CommandResult — Ok/Failed/Cancelled/TimedOut/Unknown + hint
│   └── pagination.py        # PageSpec (cursor request) / PageResult (page + next_cursor)
├── registry.py              # CommandDescriptor store + handler factory
├── executor.py              # validate → guard → execute → format (единый путь)
├── guards.py                # GuardProvider, RequiresGuard, ScopeGuard, SchemaGuard, run_guards
├── batch/
│   ├── lexer.py             # Batch DSL tokenizer (from Browser, typed)
│   ├── parser.py            # Batch DSL parser (from Browser) + $ref syntax
│   ├── planner.py           # Batch plan validator (from Browser)
│   └── executor.py          # BatchExecutor with StepContext + ProgressCallback
├── plugins/
│   ├── loader.py            # Plugin discovery + lifecycle (from Browser)
│   └── manifest.py          # Plugin manifest validation
├── render/
│   ├── renderer.py          # PlainTextRenderer + budget (from Unity)
│   ├── tree.py              # Generic hierarchy compression engine
│   └── profiles.py          # Configurable compress rules (defaults, aliases)
├── cli/                     # Stage 5 (Phase 1a)
│   ├── app.py               # BiomeCLI dispatch, ToolProvider Protocol, ToolInfo
│   ├── handlers.py          # help / list / describe / call / batch handlers
│   ├── formatters.py        # list/describe formatting, filter helpers
│   ├── generic.py           # parse_kv, exit_code_for (re-exports handlers)
│   ├── _constants.py        # builtin usage/descriptions, EXIT_MAP
│   ├── provider.py          # MCPToolProvider — only cli file importing mcp
│   ├── app_profile.py       # AppProfile — consumer-supplied identity
│   ├── connection.py        # ConnectionSpec — resolved endpoint value object
│   ├── app_config.py        # AppConfig — per-app ~/.app/cli-config.json
│   ├── env_vars.py          # BIOME_<APP>_PORT/HOST env var resolution
│   ├── ports.py             # Port file registry for multi-instance discovery
│   ├── discovery.py         # Merge lockfiles + port files → instances
│   └── resolver.py          # ConnectionResolver: flag→env→config→port_file→default
├── dsl/                     # Stage 5 (Phase 2)
│   ├── parser.py            # Parse TOOL blocks from .biome source
│   ├── codegen.py           # Generate descriptors, schema init, help, client stubs
│   └── lock.py              # Content-lock SHA256 verification
├── mcp/                     # MCP SDK integration (only subpackage importing mcp)
│   ├── __init__.py          # Context, ToolError re-exports
│   ├── compose.py           # CompactMCP, descriptor_to_annotations, ETag short-circuit
│   ├── catalog.py           # generate_catalog() + generate_system_prompt() — compact catalog for LLM system prompt
│   ├── cache.py             # CacheHint, ETagStore for result caching
│   ├── skills.py            # MCP Prompts + Resources (batch_guide, namespace_guide, catalog)
│   ├── task_bridge.py       # BatchProgressReporter → TaskStatusNotification
│   └── server.py            # Multi-mode runner (stdio/http/sse)
├── transport/
│   ├── base.py              # Transport interface (connect, send, close)
│   ├── tcp.py               # TCP framing + heartbeat (from Unity)
│   └── stdio.py             # Stdio framing (from Browser)
├── doctor.py                # Diagnostic runner skeleton (from Unity)
├── metrics.py               # Counters + timers (from Unity)
├── decisions/
│   └── generated/           # DSL-generated Python decision functions
│       ├── mutability.py    # "is this a read or write?"
│       ├── retry.py         # "transient → retry, permanent → stop"
│       ├── batch_policy.py  # "stop/continue/rollback on error"
│       ├── error_class.py   # "transient/permanent/unknown"
│       ├── permission.py    # permission ladder
│       └── versionorder.py  # semver comparison
└── py.typed
```

## DSL Architecture

DSL генерирует Python + C# из одного источника. Используется DECISION engine из biome-dsl toolchain.

```
dsl/
├── biome.project             # Toolchain pin + GENERATE targets
├── content-lock.json         # SHA256 lock (source → generated)
├── decisions/
│   ├── mutability.logic      # "read or write?" — from unity-mcp
│   ├── mutability.contract   # Expected inputs/outputs
│   ├── mutability.examples   # Test rows
│   ├── retry.logic           # Generic retry (no Unity domain reload)
│   ├── batch_policy.logic    # NEW: stop/continue/rollback
│   ├── error_class.logic     # NEW: transient/permanent/unknown
│   ├── permission.logic      # Permission ladder — from unity-mcp
│   └── versionorder.logic    # Semver — from unity-mcp
└── constructs/
    └── (future: tool.construct, feature.construct)
```

## Donors

| Module | From | Why |
|--------|------|-----|
| errors | Unity | Fuller taxonomy |
| batch/ | Browser | Typed, split into modules |
| models/result | Browser | Typed CommandResult |
| plugins/ | Browser | Full lifecycle |
| render + compress | Unity | Budget + profiles |
| transport/tcp | Unity | TCP framing |
| transport/stdio | Browser | Stdio framing |
| doctor, metrics | Unity | More complete |
| decisions | Unity | More .logic files |
| registry, executor | New | Both existing ones insufficient |

## Key Interfaces

### CommandDescriptor

```python
@dataclass(frozen=True)
class CommandDescriptor:
    name: str                    # stable identifier (e.g. "scene.inspect")
    namespace: str               # grouping (e.g. "scene")
    summary: str                 # one-line help
    params: tuple[ParamSpec, ...]
    effect: CommandEffect        # read / write / idempotent_write
    batchable: bool
    requires: frozenset[str]     # capability requirements
```

### CommandResult

```python
@dataclass(frozen=True)
class CommandResult:
    status: CommandStatus        # ok / invalid_args / failed / cancelled / timed_out / pending_input / unknown
    text: str                    # compact plain text for agent
    data: Any = None             # structured data (optional)
    complete: bool = True        # false = truncated
    error_code: str | None = None
    hint: str | None = None      # recovery instruction for the LLM
    resource_links: tuple[ResourceRef, ...] = ()  # engine-agnostic resource refs
```

### Transport (interface)

```python
class Transport(Protocol):
    async def connect(self) -> None: ...
    async def send(self, cmd: str, args: dict) -> dict: ...
    async def close(self) -> None: ...
    @property
    def connected(self) -> bool: ...
```

### GuardProvider (pre-call access control)

```python
class GuardProvider(Protocol):
    async def check(self, descriptor: CommandDescriptor, args: dict) -> GuardResult: ...

class RequiresGuard:
    """Enforces descriptor.requires against active capabilities."""
    def __init__(self, capabilities: frozenset[str]): ...

async def run_guards(guards, descriptor, args) -> GuardResult: ...
```

Built-in guards:
- `RequiresGuard` — checks `descriptor.requires` against active capabilities
- `ScopeGuard` — restricts commands to allowed namespaces
- `SchemaGuard` — pre-validates args against `descriptor.params` (type + required check)

`GuardAction` tri-state: `ALLOW | DENY | ASK`. ASK sets `elicit_prompt` for MCP elicitation.
Unity provides: `compile_errors`, `play_mode`, `domain_reload`.
Browser provides: `page_loading`, `navigation`, `cdp_disconnected`.

### BatchExecutor (variable binding + metrics)

```python
class BatchExecutor:
    async def run(self, doc: BatchDocument) -> list[StepResult]: ...
    @property
    def last_metrics(self) -> BatchMetrics | None: ...
```

Batch DSL supports `$step_id` and `$step_id.field` refs for chaining:
```
info: get_info
use_info target=$info.name count=$info.id on_error=skip
```

Features:
- `StepContext` captures each step's `result.data`, resolves refs before dispatch
- `on_error=skip|retry` per-step reserved arg — skip failed steps or retry once
- `ProgressCallback` protocol — adapters report progress (e.g. TaskStatusNotification)
- `BatchMetrics` — tracks ok/failed/skipped/retried steps + `round_trips_saved`

### Client Stubs (Code Mode support)

```python
gen_client_stubs_py(tools) -> str   # async def scene_inspect(*, path: str) -> CommandResult
gen_client_stubs_ts(tools) -> str   # declare function scene_inspect(args: {...}): Promise<CommandResult>
```

Generated from `ToolDecl` by DSL codegen. LLMs write code against stubs.
biome-mcp generates stubs, never executes the code — sandbox is adapter concern.

## Facts Injection Pattern

Core decisions define abstract rules. Engine adapters provide facts.

```python
# biome-mcp: generic retry rule
# retry.logic:
# RULE transient_connection
#   WHEN error.category == connection_lost
#   THEN retry(backoff: exponential, max: 3)

# unity adapter: provides Unity-specific facts
class UnityRetryFacts:
    domain_reload: bool       # → wait + retry
    compile_pending: bool     # → block writes

# browser adapter: provides browser-specific facts
class BrowserRetryFacts:
    page_navigating: bool     # → wait + retry
    cdp_disconnected: bool    # → reconnect + retry
```

## Stages

| Stage | Scope | Deliverables |
|-------|-------|-------------|
| 1 | Foundation | errors, descriptor, result, DSL decisions, content lock, tests |
| 2 | Execution | registry, executor, batch (from Browser), unity-mcp switches |
| 3 | Rendering | renderer, tree compress, transport (TCP + stdio) |
| 4 | Integration | browser-mcp switches, delete duplicated code |
| 5 | CLI | CLI adapter + DSL codegen, mcp 2.x via CompactMCP. **Phase 1a** (57) + **Phase 1b** routing (42) + **Phase 2** DSL (24) |

## Architecture (для Architect)

Architect проектирует каждый Stage отдельно. План в `Plans/<stage>.md` с grounded refs (file:line из доноров).

## Implementation Notes (для Developer)

- TDD: test first, fake in-memory backend
- Engine-agnostic: no `import mcp`, no Unity/CDP references
- Files < 200 lines
- Content lock: DSL-generated files verified by test

## Review Checklist (для Reviewer)

- [ ] Engine-agnostic boundary: no engine imports in `src/biome_mcp/` (except `mcp/`)
- [ ] TDD compliance: test exists before implementation
- [ ] Content lock: generated files match DSL source
- [ ] CommandResult used consistently (no raw dicts/tuples)
- [ ] Plain text default for all renderers

## MCP Roadmap Alignment (SDK 1.30.0, spec 2027-03-30)

| Roadmap Priority | Status in biome-mcp | Details |
|-----------------|---------------------|---------|
| P1: Tasks & Events | PARTIAL | ProgressCallback in BatchExecutor; full lifecycle deferred (SDK lacks server dispatch) |
| P2: Transport & Caching | DONE | CacheHint TypedDict; multi-mode server runner (stdio/http/sse); ETagStore short-circuit |
| P3: Auth & Identity | SKIP (P13) | No consumer; DPoP/agent identity are adapter concerns |
| P4: ToolAnnotations | DONE | descriptor_to_annotations() bridges CommandEffect → MCP hints |
| P4: Discovery | PARTIAL | `generate_system_prompt()` injects compact catalog + batch DSL into prompt; no `biome_catalog` meta-tool registered |
| P4: structured_output | DONE | No longer hardcoded False; opt-in per tool |
| P5: SDK DX | N/A | Extension contract is SDK-level concern |
| Server-initiated events | MISSING | Noted for future; SDK lacks server dispatch |
| Capability scoping | DONE | ScopeGuard via RequiresGuard + descriptor.requires |

**Boundary rule (P25):** MCP protocol types stay in `mcp/` subpackage.
Core models (`CommandResult`, `CommandDescriptor`) never import `mcp`.
Bridge functions convert at the boundary.

## Token Efficiency

Strategies for minimising LLM token consumption across MCP tool calls.

### Batch DSL as compact protocol (Code Mode equivalent)

The Batch DSL (`batch/`) lets agents pack multiple tool calls in a single text block:
```
info: get_info
use_info target=$info.name count=$info.id
```
Variable refs (`$step_id.field`) chain results without LLM round-trips.

### Compact catalog in system prompt (progressive discovery)

`generate_system_prompt(mcp)` (`mcp/catalog.py`) returns `# Tools` (grouped catalog
`ns: tool(p1,p2) | ...`, capped at `max_catalog_chars=800`), `# Batch DSL` and optional
`# Namespaces` hints. Tool schemas stay on the server side.
Planned: a `biome_catalog` meta-tool for on-demand schemas (not implemented).
Target: 95% catalog size reduction for initial handshake (not measured).

### Cursor pagination (PageSpec / PageResult)

`models/pagination.py`: `PageSpec(limit=50, cursor=None)` decodes an opaque base64 offset cursor.
`PageResult.from_slice(items, offset, limit, total)` returns `items`, `total`, `next_cursor`, `has_more`.
Engine-agnostic. Not yet wired into any tool handler.

### SchemaGuard (fail fast on bad args)

`guards.py`: `SchemaGuard` checks args against `descriptor.params` (missing required, primitive type).
On violation it returns `DENY` with `INVALID_ARGUMENTS: ...` and an `elicit_prompt` showing the required signature.
Saves a failed round-trip. Not yet added to the default guard chain.

### CompactMCP schema hooks (truncate_descriptions)

`CompactMCP` applies `SchemaHook` callables to every registered tool schema:
- `strip_titles` — removes redundant `title` keys from JSON Schema properties
- `forbid_extra_properties` — tightens schema, reduces LLM hallucinated args
- `inject_descriptions` / `inject_extras` — adds only needed metadata
Adapters can stack a `truncate_descriptions` hook to cap description length.

### ETag short-circuit

`ETagStore` (`mcp/cache.py`) hashes `name + args + text` into a 16-char SHA-1 ETag.
`CompactMCP(etag_cache=True)` checks the store before the tool runs. The store is keyed on
`name + args` only. On any repeat call with identical args it returns a text result
`not_modified etag=<hex>` and skips the handler. The first call runs the tool and stores the ETag.
This is an MCP tool result, not HTTP 304 / `If-None-Match`.
Known limit: the check does not compare current data, so a changed result still returns `not_modified`
until the store entry is evicted (maxsize 256, FIFO). Use only for idempotent reads where that is acceptable.

### gen_batch_examples() for LLM context injection

`dsl/codegen.py`: `gen_batch_examples(tools)` generates compact batch DSL examples
grouped by namespace with `$step_id.field` variable binding. Injected into system
prompt via `generate_system_prompt()` so LLMs learn the DSL syntax with minimal tokens.

### BatchMetrics for KPI tracking

`batch/executor.py`: `BatchMetrics` dataclass tracks per-batch execution KPIs:
`total_steps`, `ok_steps`, `failed_steps`, `skipped_steps`, `retried_steps`.
`round_trips_saved` property returns `max(0, total_steps - 1)`.
Access via `executor.last_metrics` after `run()`.

### MCP Skills layer (Prompts + Resources)

`mcp/skills.py`: `register_skills(server, catalog_text, namespace_help)` registers:
- **Prompt `batch_guide`** — Batch DSL syntax + variable binding examples (on demand)
- **Prompt `namespace_guide(namespace=...)`** — per-namespace tool help
- **Resource `biome://catalog`** — compact tool catalog as application context

Skills Over MCP pattern: Prompts are user-controlled (slash-commands), Resources
are application-controlled (auto-injected context).

### MCP Task bridge

`mcp/task_bridge.py`: `BatchProgressReporter(send_notification, task_id)` implements
`ProgressCallback` — sends `TaskStatusNotification` after each batch step.
State transitions: running → completed | failed.

### CommandResult.hint for error recovery

`CommandResult.error("code", "msg", hint="try foo=bar")` — recovery instruction
for the LLM. `SchemaGuard` fills `hint` with the corrected call template on arg errors.
`GuardResult.elicit_prompt` pipes through to `hint` at the adapter level.

### ResourceRef for engine-agnostic resource links

`models/resource_ref.py`: `ResourceRef(uri, name, mime_type)` — engine-agnostic.
Converted to `mcp.types.ResourceLink` at the MCP boundary in adapters.
`CommandResult.resource_links` carries zero or more refs per result.

## Best Practices for Consumers

### Tool Design (for adapter developers)

- **Naming:** `namespace.verb_noun`, ≤20 chars. Noun-first groups in listings.
- **Params:** ≤4 per tool. Mark only truly required as `required=True`. Use enums in description.
- **Results:** Plain text by default (2-3x smaller than JSON). Actionable error messages.
- **Split read/write:** Separate tools compose in batch via `$ref`. Combined tools don't.
- **blast_radius:** 0=single-object, 1=scope, 2+=project. Maps to ToolAnnotations.

### Token Efficiency (for LLM agents)

1. **Use batch DSL** for >1 related command — saves N-1 round-trips
2. **Enable `etag_cache=True`** on CompactMCP for READ-heavy tools
3. **Inject `generate_system_prompt()`** instead of raw JSON schema dump
4. **Stack schema hooks:** `strip_titles` + `forbid_extra_properties` + `truncate_descriptions(80)`
5. **Use `on_error=skip`** in batch for optional steps — avoids LLM retry loops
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
`hint` contains the corrected call template: `"scene.create name=<str> parent=<str>"`.
Saves 1 wasted round-trip + 1 error-interpretation round-trip = ~500 tokens.
