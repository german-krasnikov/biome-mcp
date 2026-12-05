"""Run the pinned data compiler and execute handwritten Python service examples."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

DSL = Path(__file__).resolve().parent
sys.path.insert(0, str(DSL.parent / "src"))

NATIVE_CONTRACTS = (
    "app-config",
    "batch-limits",
    "batch-metrics",
    "module-surface",
    "page-result",
    "param-decl",
    "retry-policy",
    "schema-guard",
    "step-ref",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def trace(receipt: dict | Path) -> None:
    if target := os.getenv("BIOME_CHECK_TRACE"):
        with Path(target).open("a", encoding="utf-8") as file:
            file.write((str(receipt) if isinstance(receipt, Path) else json.dumps(receipt)) + "\n")


def check(source, callback, *args) -> bool:
    try:
        callback(source, *args)
    except (ValueError, SyntaxError, OSError) as exc:
        print(f"{source.relative_to(DSL.parent)}:1:1: RUNTIME_DSL: {exc}", file=sys.stderr)
        return False
    return True


def check_models() -> bool:
    # The pinned compiler needs --target when checking a declaration without example rows.
    # Compile into a temporary directory so the check can reuse the regular compiler.
    with tempfile.TemporaryDirectory() as working:
        clean = True
        for name in NATIVE_CONTRACTS:
            result = subprocess.run(
                [
                    os.environ["BIOME_NODE"],
                    os.environ["BIOME_CLI"],
                    "data",
                    "generate",
                    "--contract",
                    str(DSL / "models" / f"{name}.data-contract"),
                    "--target",
                    "py",
                    "--out",
                    str(Path(working) / f"{name}.py"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode:
                clean = False
                print(result.stderr or result.stdout, file=sys.stderr, end="")
        return clean


def check_examples(path: Path, run, scope: str) -> None:
    source = path.read_bytes().decode("utf-8")
    rows = [
        line.strip() for line in source.splitlines() if line.strip() and not line.startswith("#")
    ]
    cases = {}
    for header, given, expected in zip(rows[::3], rows[1::3], rows[2::3], strict=True):
        require(
            header.startswith("EXAMPLE ") and len(header) > 8, f"invalid case header {header!r}"
        )
        case = header.removeprefix("EXAMPLE ")
        require(case not in cases, f"duplicate example {case!r}")
        if scope == "completion":
            require(given == "SOURCE" or given.startswith("SOURCE "), "expected SOURCE")
            require(expected in {"EXPECT is_done true", "EXPECT is_done false"}, "invalid EXPECT")
            inputs = given.removeprefix("SOURCE").lstrip()
            output = expected.endswith("true")
        else:
            require(
                given.startswith("GIVEN ") and expected.startswith("EXPECT "),
                "expected GIVEN and EXPECT",
            )
            inputs = json.loads(given.removeprefix("GIVEN "))
            output = json.loads(expected.removeprefix("EXPECT "))
            require(
                isinstance(inputs, dict) and isinstance(output, dict) and output,
                "expected JSON objects and at least one assertion",
            )
        cases[case] = inputs, output
    require(bool(cases), "expected at least one example")
    failures = []
    for case, (inputs, output) in cases.items():
        try:
            actual = run(inputs)
            if isinstance(output, dict):
                actual = {name: actual[name] for name in output}
            require(
                json.dumps(actual, sort_keys=True) == json.dumps(output, sort_keys=True),
                f"expected {output!r}, got {actual!r}",
            )
        except Exception as exc:
            failures.append(f"{case}: {exc}")
    trace(
        {
            "schemaVersion": 1,
            "surface": "examples",
            "source": str(path),
            "sourceDigest": sha256(source.encode()).hexdigest(),
            "scope": scope,
            "stage": "executed",
            "executionObserved": True,
            "complete": True,
            "caseIds": list(cases),
            "executed": len(cases),
            "passed": len(cases) - len(failures),
            "failed": len(failures),
            "skipped": 0,
        }
    )
    require(not failures, "\n".join(failures))


def check_enum(path: Path, enum) -> None:
    tags = "|".join(member.value for member in enum)
    expected = f"DSL 1\nENUM {enum.__name__} {tags}"
    require(
        path.read_text(encoding="utf-8").rstrip("\n") == expected,
        f"expected {enum.__name__} values {tags}",
    )
    trace(path)


def main() -> int:
    from runtime_examples import breaker, completion, run_follow, run_tcp

    from biome_mcp.batch.executor import OnError
    from biome_mcp.batch.model import LexicalKind
    from biome_mcp.errors import ErrorCode
    from biome_mcp.guards import GuardAction
    from biome_mcp.models.descriptor import CommandEffect
    from biome_mcp.models.result import CommandStatus

    examples = {
        DSL / "follow/completion.examples": (completion, "completion"),
        DSL / "follow/follow.examples": (run_follow, "follow-loop"),
        DSL / "services/circuit-breaker.examples": (
            lambda given: breaker(**given),
            "circuit-breaker",
        ),
        DSL / "services/tcp-session.examples": (run_tcp, "tcp-session"),
    }
    enums = {
        "command-effect": CommandEffect,
        "command-status": CommandStatus,
        "error-code": ErrorCode,
        "guard-action": GuardAction,
        "lexical-kind": LexicalKind,
        "on-error": OnError,
    }
    results = [check_models()]
    for name, enum in enums.items():
        results.append(check(DSL / "models" / f"{name}.data-contract", check_enum, enum))
    for path, (run, scope) in examples.items():
        results.append(check(path, check_examples, run, scope))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
