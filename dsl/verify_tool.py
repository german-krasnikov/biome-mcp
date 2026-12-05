"""Verify TOOL examples and compare the emitted Python to the SDK generators."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
CONSTRUCTS = ROOT / "dsl" / "constructs"
EXAMPLES = CONSTRUCTS / "tool.examples"
PROJECT = """\
CONSTRUCTS constructs
GENERATE descriptors render --surface tools {dir}/tools.biome py_descriptor {dir}/descriptors.py
GENERATE schemas render --surface tools {dir}/tools.biome py_schema {dir}/schemas.py
"""


def declarations_from_examples() -> str:
    sources = []
    for block in EXAMPLES.read_text(encoding="utf-8").split("\nEXAMPLE "):
        lines = [line.lstrip() for line in block.splitlines()]
        if any(line.startswith("EXPECT diagnostic ") for line in lines):
            continue
        sources.extend(
            line.removeprefix("SOURCE ") for line in lines if line.startswith("SOURCE ")
        )
    return "\n".join(sources) + "\n"


def load_rendered_python(cli: Path, declarations: str) -> tuple[str, str]:
    biome = [os.getenv("BIOME_NODE", "node"), str(cli.resolve())]
    subprocess.run([*biome, "verify", "--construct-examples", str(EXAMPLES)], check=True)
    with TemporaryDirectory(prefix="biome-tool-") as temporary:
        workspace = Path(temporary)
        (workspace / "constructs").symlink_to(CONSTRUCTS, target_is_directory=True)
        (workspace / "tools.biome").write_text(declarations, encoding="utf-8")
        project = workspace / "biome.project"
        project.write_text(PROJECT, encoding="utf-8")
        subprocess.run(
            [*biome, "generate", "--project", str(project)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return (
            (workspace / "descriptors.py").read_text(encoding="utf-8"),
            (workspace / "schemas.py").read_text(encoding="utf-8"),
        )


def execute(source: str) -> dict:
    namespace: dict = {}
    exec(source, namespace)  # noqa: S102
    return namespace


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", choices=("generate", "check"))
    parser.add_argument("--cli", default=os.getenv("BIOME_CLI"), type=Path)
    args = parser.parse_args()
    if args.cli is None:
        parser.error("pass the path to the Biome DSL CLI with --cli or set BIOME_CLI")

    sys.path.insert(0, str(ROOT / "src"))
    from biome_mcp.dsl.codegen import gen_descriptors, gen_schema_init
    from biome_mcp.dsl.parser import parse_tools

    declarations = declarations_from_examples()
    descriptor_source, schema_source = load_rendered_python(args.cli, declarations)
    tools = parse_tools(declarations)
    native_descriptors = execute(descriptor_source)
    sdk_descriptors = execute(gen_descriptors(tools))
    for tool in tools:
        symbol = tool.name.replace(".", "_").upper()
        if native_descriptors[symbol] != sdk_descriptors[symbol]:
            raise ValueError(f"{tool.name}: rendered descriptor differs from the Python SDK")

    native_registry, sdk_registry = Mock(), Mock()
    execute(schema_source)["init"](native_registry)
    execute(gen_schema_init(tools))["init"](sdk_registry)
    if native_registry.capture.call_args_list != sdk_registry.capture.call_args_list:
        raise ValueError("rendered schemas differ from the Python SDK")

    if trace := os.getenv("BIOME_CHECK_TRACE"):
        # The renderer reads through a temporary symlink removed before check reads its trace.
        with Path(trace).open("a", encoding="utf-8") as file:
            file.write(f"{(CONSTRUCTS / 'tool.construct').resolve()}\n")


if __name__ == "__main__":
    main()
