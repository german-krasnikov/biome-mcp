# Development

Verify a source checkout with Python 3.11 or later:

```sh
uv sync --extra dev
uv run --extra dev python dsl/generate_surfaces.py check
uv run --extra dev python -m pytest -q -n 3 --dist worksteal
```

The [DSL generation guide](https://github.com/german-krasnikov/biome-mcp/blob/master/dsl/README.md) explains how to build the pinned compiler and verify the generated Python policies, models and surfaces. The development extra also includes the Code Mode client used by the integration tests.

## Where changes belong

- Generic dispatch, compact discovery, batch execution, CLI and transport building blocks live here.
- Shared editor rules such as reference verification belong in [Biome Editor Contracts](https://german-krasnikov.github.io/biome-game-engine-core-mcp/).
- Native scene access, plugin lifecycle and executable launch commands belong in the adapter that owns that runtime.

See the [source architecture map](https://github.com/german-krasnikov/biome-mcp/blob/master/AI/architecture.md) and [live audit instructions](https://github.com/german-krasnikov/biome-mcp/blob/master/tests/README.live-engine-efficiency.md) for connected-engine verification.

## Preview this site

```sh
uvx --from mkdocs==1.6.1 mkdocs build --strict
uvx --from mkdocs==1.6.1 mkdocs serve
```

The documentation workflow checks pull requests and publishes the default branch to GitHub Pages.
