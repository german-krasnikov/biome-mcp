# Live engine token audit

This opt-in check uses the installed engine CLIs and starts both default and full-profile MCP servers over stdio. It measures the exact JSON-RPC response lines and CLI stdout in UTF-8 bytes and `o200k_base` tokens. The audit verifies the discovery and help surfaces, native text and JSON trees, optional IDs and subtree limits, field selection, conditional reads, and PNG delivery.

Set up the [libGDX](../../biome-libgdx-mcp/README.md) and [Cocos Creator](../../biome-cocos-mcp/README.md) adapters from sibling checkouts. Make sure both CLI launchers are available on `PATH` and use the shared `biome-mcp` checkout. Run these commands from the `biome-mcp` root:

```sh
audit_deps="$(mktemp -d)"
uv pip install --target "$audit_deps" tiktoken

(cd ../biome-libgdx-mcp && ./gradlew :test-project-3d:installDist)
PYTHONPATH="$audit_deps" ../biome-libgdx-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency libgdx
```

The libGDX run launches a disposable copy of the desktop 3D fixture. It creates a marker in that copy to verify that an old ETag returns fresh output after an edit.

Open the Cocos 3D fixture scene in Creator, wait for the bridge to report a ready scene, and leave the scene idle while the audit reads it. Supply the actual open project path:

```sh
PYTHONPATH="$audit_deps" ../biome-cocos-mcp/server/.venv/bin/python \
  -m tests.live_engine_efficiency cocos --project /absolute/path/to/creator/project
```

Use `--cli /absolute/path/to/launcher` if a launcher is outside `PATH`. The Cocos run reads the Creator editor viewport and does not change the project.
