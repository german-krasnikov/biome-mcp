# Live engine token audit

This opt-in check uses the installed engine CLIs and starts both default and full-profile MCP servers over stdio. It measures the exact JSON-RPC response lines and CLI stdout in UTF-8 bytes and `o200k_base` tokens. The audit verifies the discovery and help surfaces, native text and JSON trees, default actionable IDs, subtree limits and child-page continuation, field selection, conditional reads, and PNG delivery.

Set up the [libGDX adapter](https://github.com/german-krasnikov/biome-libgdx-mcp#quickstart) and [Cocos Creator adapter](https://github.com/german-krasnikov/biome-cocos-mcp#quickstart) in sibling checkouts. The commands below use the launchers installed in each adapter’s `server/.venv/bin` directory. Run them from the `biome-mcp` root.

```sh
audit_deps="$(mktemp -d)"
uv pip install --target "$audit_deps" tiktoken

(cd ../biome-libgdx-mcp && ./gradlew :test-project-3d:installDist)
PYTHONPATH="$PWD/src:$audit_deps" ../biome-libgdx-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency libgdx --cli ../biome-libgdx-mcp/server/.venv/bin/libgdx-mcp
```

The libGDX run launches a disposable copy of the desktop 3D fixture. It creates a marker in that copy to verify that an old ETag returns fresh output after an edit.

To check only the discovery budget, run the two commands below from the same shell.
Each starts the installed adapter twice over stdio, negotiates the current protocol
with `server/discover` and compares the complete `tools/list` response lines.
The check requires four compact tools and at least 95% fewer `o200k_base` tokens
than the corresponding full catalog. Both checks run with the editors closed.
Prepending `src` selects this checkout even if the CLI has its own installed copy.

```sh
PYTHONPATH="$PWD/src:$audit_deps" ../biome-libgdx-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency libgdx --catalog-only \
  --cli ../biome-libgdx-mcp/server/.venv/bin/libgdx-mcp
PYTHONPATH="$PWD/src:$audit_deps" ../biome-cocos-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency cocos --catalog-only \
  --cli ../biome-cocos-mcp/server/.venv/bin/cocos-mcp
```

Open the Cocos 3D fixture scene in Creator, wait for the bridge to report a ready scene, and leave the scene idle while the audit reads it. Supply the actual open project path:

```sh
PYTHONPATH="$PWD/src:$audit_deps" ../biome-cocos-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency cocos --project /absolute/path/to/creator/project \
  --cli ../biome-cocos-mcp/server/.venv/bin/cocos-mcp
```

If the appropriate launcher is already on `PATH`, omit `--cli`. The Cocos run reads the Creator editor viewport and does not change the project.

## Whole-task model usage

Use a logged-in Codex CLI and the installed libGDX adapter. Build the disposable world fixture once before running the paired tests. Keep the runtime and adapter versions fixed during the run.

```sh
(cd ../biome-libgdx-mcp && ./gradlew :test-project-3d:installDist)
(cd ../biome-libgdx-mcp && uv sync --project server --locked --reinstall-package biome-mcp)
../biome-libgdx-mcp/server/.venv/bin/python -m tests.model_task_efficiency \
  --cli ../biome-libgdx-mcp/server/.venv/bin/libgdx-mcp --repeats 1
```

The runner emits JSON Lines to stdout and fixture startup messages to stderr. It opens separate ephemeral Codex sessions for compact and full profiles and alternates their order. Each attempt starts a disposable native world. It verifies the answer against the engine, counts unsuccessful attempts in total input and output tokens, and reports cache reads and writes separately. Cached input is already included in Codex input tokens. A timeout or missing usage makes the aggregate cost per success unknown. The reported time includes the host session, post-task engine check and fixture shutdown. Provider cache state is host-managed. Increasing `--repeats` repeats both tasks in both profiles.

## Live child-page regressions

For the live Cocos child-page regression, create a disposable 3D fixture with
205 direct children under `SignalTower`, open the project in Creator and run the
wide-tree audit. It checks the complete order across pages, edits exactly one
UUID among duplicate names, and verifies that inserting a sibling invalidates
the old cursor. The audit undoes its edits.

```sh
wide_tree_project="$(mktemp -d)/project"
node ../biome-cocos-mcp/cocos-extension/scripts/prepare-fixture.cjs --wide-tree "$wide_tree_project"
# Open the project in Creator before running the probe.
PYTHONPATH="$PWD/src:$audit_deps" ../biome-cocos-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency cocos --project "$wide_tree_project" --wide-tree \
  --cli ../biome-cocos-mcp/server/.venv/bin/cocos-mcp
```

The libGDX Scene2D fixture checks bounded child pages, stale cursors after
reordering and edits by stable actor ID in the existing live scene suite.

```sh
(cd ../biome-libgdx-mcp && ./gradlew :test-project:installDist)
(cd ../biome-libgdx-mcp &&
  PYTHONPATH="../biome-mcp/src:$audit_deps" server/.venv/bin/python tests/run_live.py --lane stdio)
```
