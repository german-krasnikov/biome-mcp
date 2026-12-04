"""Adapter for the project manifest's script step."""

import sys
from importlib import import_module
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

if __name__ == "__main__":
    import_module("biome_mcp.dsl.surface_gen").main(check=sys.argv[1:2] == ["check"])
