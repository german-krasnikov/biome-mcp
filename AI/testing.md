# Testing and generated code

## What CI runs

`.github/workflows/ci-python.yml`, on Python 3.11 and 3.12:

```sh
python -m pip install '.[dev]'
python dsl/generate_surfaces.py check
python -m pytest -q -n 3 --dist worksteal
```

`.github/workflows/docs.yml` builds the site strictly and publishes it from `master`. Run the same build locally:

```sh
uvx --from mkdocs==1.6.1 mkdocs build --strict
```

It writes `site/`, which Git ignores. A strict build does not fail on a broken anchor, so check anchors yourself.

## Test layout

The suite needs no editor, game, network service or credentials. `pyproject.toml` sets `testpaths = ["tests"]` and `asyncio_mode = "auto"`.

| Path | Covers |
|---|---|
| `tests/batch/` | Lexer, parser, executor |
| `tests/cli/` | `BiomeCLI`, provider, follow, discovery. `conftest.py` has `FakeToolProvider` and `run_cmd` |
| `tests/dsl/` | `TOOL` parser and code generation, freshness of generated files |
| `tests/mcp/` | Compact surface, `engine_cli`, ETag, skills, protocol versions, Code Mode |
| `tests/models/` | Result, descriptor, pagination, resource links |
| `tests/transport/` | Framing, ledger, heartbeat, `TcpSession`, port files |
| `tests/test_*.py` | Guards, errors, lockfiles, breaker, metrics, hooks, and offline scoring of model runs |

Run one file with `uv run --extra dev python -m pytest -q tests/cli/test_provider.py`.

`tests/mcp/test_code_mode.py` is the working example of composing tools with FastMCP's `CodeModeClient`. The `dev` extra installs what it needs.

## Not tests: do not run them casually

pytest does not collect these. They need installed adapters, a live editor or a logged-in model host, and some edit a scene.
The [live measurement guide](../tests/README.live-engine-efficiency.md) covers the first two. For the others, read the script's docstring and arguments first.

- `tests/live_engine_efficiency.py`
- `tests/model_task_efficiency.py`
- `tests/ecosystem_task_kpi.py`
- `tests/unreal_task_kpi.py`
- `tests/unity_startup_profile.py`

## After a change to the CLI, batch or validation

Docs quote real output. Run these again and compare with `docs/claude-code.md` and `docs/cli-gallery.md`:

```sh
uv run python docs/gallery-example.py tool --seconds 12 --fps 24
uv run python docs/gallery-example.py batch --seconds 12 --fps 24 --kib-per-frame 128
uv run python docs/gallery-workflow.py schema
uv run python docs/gallery-workflow.py test
uv run python docs/gallery-workflow.py invalid
```

The batch example has its own dispatch function. It does not call the `frame_count` tool.

`README.md` and `docs/cli-gallery.md` also quote the errors, exit codes and typo hint of a small `capture` project.
Build the quick start project, but replace the Git address with your checkout: `uv add --editable /path/to/biome-mcp`.
The pinned commit would test old code. Then run those commands again. No script or test checks these outputs.

## Generated code

`biome.project` pins the compiler revision and lists the targets.

| Target | Source | Output |
|---|---|---|
| Decision policies | `dsl/services/*.logic` and `*.contract`, `dsl/follow/follow.logic` and `follow.contract` | `src/biome_mcp/decisions/` |
| Data models | `dsl/models/*.data-contract` named in `biome.project` | `src/biome_mcp/models/generated/` |
| Module surfaces | `dsl/surfaces/*.module-surface` | `src/biome_mcp/surfaces/__init__.py` |
| Runtime check | `dsl/check_runtime.py`: enums and examples against the handwritten code | Pass or fail |
| `TOOL` contract check | `dsl/verify_tool.py`: rendered descriptors against the Python SDK | Pass or fail |

Module surfaces regenerate with Python alone:

```sh
uv run --extra dev python dsl/generate_surfaces.py
```

The other targets need the DSL compiler, whose repository is not public. The [DSL build guide](../dsl/README.md) has the commands.
CI runs neither the runtime check nor the `TOOL` contract check.
`dsl/check_runtime.py` compares `ErrorCode`, `CommandStatus`, `CommandEffect`, `GuardAction`, `LexicalKind` and `OnError` with their contracts and runs the `.examples` files.

Freshness tests compare the source hash in each generated header. They also require equal values for `CommandStatus` and `LexicalKind`, and equal field names for `CommandResult`, `ResourceRef` and `ParsedArg`.
Changing one of those needs the contract in `dsl/models/` and a regenerated file, so it needs the compiler.
A hand edit of `decisions/*_policy.py` passes pytest. `generate_surfaces.py check` compares `surfaces/__init__.py` byte for byte.
When you change a `.logic` file, change the handwritten runtime too: `circuit_breaker.py`, `cli/follow.py`, `cli/resolver.py` or `transport/persistent.py` under `src/biome_mcp/`.

## Gaps

- No test uses `SendPipelineMixin`, so the no-resend rule for sent commands is unguarded.
- `uv run --extra dev ruff check .` reports errors on the current code. CI does not run it.
