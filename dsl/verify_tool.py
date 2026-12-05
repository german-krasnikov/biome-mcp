"""Verify TOOL examples and compare the emitted Python to the SDK generators."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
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
GENERATE collision render --surface tools {dir}/collision.biome py_descriptor {dir}/collision.py
"""
EXPECTED_DESCRIPTORS = {
    "SCENE_INSPECT": ("scene.inspect", "read"),
    "SCENE_SET_ACTIVE": ("scene.set_active", "write"),
    "CONFIGURE": ("configure", "idempotent_write"),
    "HEALTH": ("health", "read"),
}
COLLISION = """\
TOOL scene.inspect "a" read
END
TOOL scene_inspect "b" write
END
"""


def example_sources() -> Iterator[tuple[str, list[str]]]:
    for block in EXAMPLES.read_text(encoding="utf-8").split("\nEXAMPLE "):
        lines = [line.lstrip() for line in block.splitlines()]
        source = "\n".join(
            line.removeprefix("SOURCE ") for line in lines if line.startswith("SOURCE ")
        )
        if source:
            diagnostics = [
                line.split()[2] for line in lines if line.startswith("EXPECT diagnostic ")
            ]
            yield source + "\n", diagnostics


def load_rendered_python(biome: list[str], declarations: str) -> tuple[str, str, str]:
    with TemporaryDirectory(prefix="biome-tool-") as temporary:
        workspace = Path(temporary)
        (workspace / "constructs").symlink_to(CONSTRUCTS, target_is_directory=True)
        (workspace / "tools.biome").write_text(declarations, encoding="utf-8")
        (workspace / "collision.biome").write_text(COLLISION, encoding="utf-8")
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
            (workspace / "collision.py").read_text(encoding="utf-8"),
        )


def execute(source: str) -> dict:
    namespace: dict = {}
    exec(source, namespace)  # noqa: S102
    return namespace


def check_descriptors(namespace: dict, descriptor_type: type) -> None:
    actual = {
        symbol: (value.name, value.effect.value)
        for symbol, value in namespace.items()
        if isinstance(value, descriptor_type)
    }
    if actual != EXPECTED_DESCRIPTORS:
        raise ValueError(f"descriptor inventory differs: {actual!r}")


def check_collision(source: str) -> None:
    try:
        execute(source)
    except ValueError as exc:
        expected = ("SCENE_INSPECT", "'scene.inspect'", "'scene_inspect'")
        if all(part in str(exc) for part in expected):
            return
        raise
    raise ValueError("colliding descriptor symbols were accepted by rendered Python")


def check_duplicate_params(
    examples: list[tuple[str, list[str]]], parse_tools: Callable[[str], object],
) -> None:
    duplicates = [source for source, diagnostics in examples if "DECLARE_DUPLICATE" in diagnostics]
    if not duplicates:
        raise ValueError("no duplicate PARAM example to verify against the Python SDK")
    for source in duplicates:
        try:
            parse_tools(source)
        except SyntaxError as exc:
            if "duplicate PARAM" not in str(exc):
                raise
        else:
            raise ValueError("duplicate PARAM was accepted by the Python SDK")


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
    from biome_mcp.models.descriptor import CommandDescriptor

    biome = [os.getenv("BIOME_NODE", "node"), str(args.cli.resolve())]
    subprocess.run([*biome, "verify", "--construct-examples", str(EXAMPLES)], check=True)
    examples = list(example_sources())
    declarations = "".join(source for source, diagnostics in examples if not diagnostics)
    descriptor_source, schema_source, collision_source = load_rendered_python(biome, declarations)
    check_collision(collision_source)
    check_duplicate_params(examples, parse_tools)

    tools = parse_tools(declarations)
    native_descriptors = execute(descriptor_source)
    sdk_descriptors = execute(gen_descriptors(tools))
    check_descriptors(native_descriptors, CommandDescriptor)
    check_descriptors(sdk_descriptors, CommandDescriptor)
    for symbol in EXPECTED_DESCRIPTORS:
        if native_descriptors[symbol] != sdk_descriptors[symbol]:
            raise ValueError(f"{symbol}: rendered descriptor differs from the Python SDK")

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
