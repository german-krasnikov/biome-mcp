# Notes for maintainers and coding agents

biome-mcp is a Python library for FastMCP servers and their command lines, not a ready-to-run server.
It adds a CLI to a server, offers a four-tool compact catalog, chains batch steps from Python and has TCP parts for editor bridges.
The program that uses it (an adapter) owns the tools, the application connection and the permissions.

## Index

| Read | For |
|---|---|
| [architecture.md](architecture.md) | Processes, request paths, modules, invariants, failures, extension points |
| [testing.md](testing.md) | Tests, CI, generated code, scripts that need live editors |
| [DSL build guide](../dsl/README.md) | Regenerating the Python sources |
| [Development page](../docs/development.md) | The same checks on the documentation site |
| [Live measurement guide](../tests/README.live-engine-efficiency.md) | Measuring against real editors and a model |

## Where things live

| Path | Contents |
|---|---|
| `src/biome_mcp/` | The package. Only this goes into the wheel |
| `dsl/` | DSL sources, constructs and checks for the generated files |
| `tests/` | pytest suite, plus measurement scripts for real editors |
| `docs/` | MkDocs site and the images that the README uses |
| `README.md` | GitHub start page. Not part of the site |
| `.github/workflows/` | `ci-python.yml` (tests), `docs.yml` (site) |

## Which file owns which fact

Paths without a top directory are under `src/biome_mcp/`.

| Fact | Owner |
|---|---|
| Package version | `pyproject.toml` and `__version__` in `__init__.py`. Change both, and `README.md`, which states it |
| Python and FastMCP versions | `pyproject.toml`. FastMCP is pinned exactly, and `README.md` and `docs/cli-gallery.md` repeat it. On upgrade, recheck `_legacy_output_schema` in `mcp/agent_catalog.py`, a copy of FastMCP behaviour |
| Commit that new users install | The quick start in `README.md`. It does not move by itself |
| Exit codes, built-in command help | `cli/_constants.py` |
| Error codes | `errors.py` |
| Batch grammar and limits | `batch/lexer.py`, `batch/parser.py`, `batch/model.py` |
| Batch guide that agents read | `mcp/skills.py` |
| Names of the four compact tools | The functions in `register_agent_tools` (`mcp/agent_surface.py`) and `AGENT_TOOLS` (`mcp/agent_catalog.py`). Change both |
| DSL compiler pin and generated targets | `biome.project` |
| Site navigation | `mkdocs.yml` |
| Example outputs shown in docs | `docs/gallery-example.py` and `docs/gallery-workflow.py`: `docs/claude-code.md` and tasks 4 and 5 of `docs/cli-gallery.md` |
| | The small `capture` project: the CLI errors and exit codes in `README.md` and `docs/cli-gallery.md` |
| | Elsewhere: gallery tasks 1 to 3 and the Cocos tool count come from [biome-cocos-mcp](https://github.com/german-krasnikov/biome-cocos-mcp), the `fastmcp call` reply from FastMCP's CLI. `docs/index.md` has its own example |
| Text inside `docs/assets/*.svg` | Hand-kept copies of real output. No generator is in the repository, so check them after a change to messages or exit codes |

## Do not edit: generated files

- `src/biome_mcp/decisions/*_policy.py`
- `src/biome_mcp/models/generated/*.py`
- `src/biome_mcp/surfaces/__init__.py`

Edit the source under `dsl/` and regenerate. The runtime imports none of these files.
It runs handwritten code for the same behaviour, so a change needs both. See [testing.md](testing.md#generated-code).

## Everyday commands

From the repository root, with Python 3.11+ and [uv](https://docs.astral.sh/uv/):

```sh
uv sync --extra dev
uv run --extra dev python dsl/generate_surfaces.py check
uv run --extra dev python -m pytest -q -n 3 --dist worksteal
```

## Known limits

Check the code before you rely on this list, and delete an entry when you fix it.

- CLI `batch` does not resolve `$label` references and runs every step after a failure. It passes `on_error` to the tool as an ordinary argument: plain `FastMCP` rejects the step (exit 3), `CompactMCP` drops the argument. Only `BatchExecutor` implements both, although `BATCH_GUIDE` (`mcp/skills.py`) describes them.
- The library registers no batch MCP tool. An adapter exposes its own.
- `MCPToolProvider` returns text only, with no `data`. It cannot feed `$label.field` references.
- `CompactMCP` drops unknown argument names without an error unless `reject_unknown_args=True`. Plain `FastMCP` rejects them.
- Compact reads apply `fields`, `etag` and clipping only to object results. A `str`, number or list result passes through unchanged.
- The CLI guesses value types from the text. `123` becomes a number and `yes` becomes true, even for a text parameter.
- An exception raised inside a tool reaches the CLI as `internal_error`, exit 1. FastMCP's `ValidationError` is the exception: exit 3.
- With a circuit breaker configured, invalid arguments count as failures.
- Guards run only if your code calls `run_guards`.
- `batchable`, `timeout_ms` and `BatchLimits.max_json_depth` are declared but not enforced.
- A batch label that contains a dot cannot be referenced.
- `gen_batch_examples` labels the first line of every namespace with two or more tools `s1`. Its output parses only if at most one namespace is that large and it comes first.
- Nothing reads `RetryPolicy`. `SendPipelineMixin` takes its retry settings from bridge attributes.
- The package is not on PyPI. Consumers install it from Git.
- The DSL compiler repository is not public.
