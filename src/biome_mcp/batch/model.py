"""Batch document model — parser output shape."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class LexicalKind(StrEnum):  # dsl/models/lexical-kind.data-contract
    BARE = "bare"
    QUOTED = "quoted"
    BOOLEAN = "boolean"
    NULL = "null"
    NUMBER = "number"
    JSON_LITERAL = "json_literal"
    REF = "ref"


@dataclass(frozen=True, slots=True)
class StepRef:  # dsl/models/step-ref.data-contract
    step_id: str
    field: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedArg:  # dsl/models/parsed-arg.data-contract
    key: str
    kind: LexicalKind
    raw: str
    value: Any


@dataclass(frozen=True, slots=True)
class ParsedCommand:  # dsl/models/parsed-command.data-contract
    step_id: str
    ordinal: int
    line_no: int
    name: str
    args: tuple[ParsedArg, ...]
    explicit_label: bool


@dataclass(frozen=True, slots=True)
class BatchDocument:  # dsl/models/batch-document.data-contract
    commands: tuple[ParsedCommand, ...]
    source_lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BatchLimits:  # dsl/models/batch-limits.data-contract
    max_bytes: int = 65536
    max_commands: int = 128
    max_json_depth: int = 16

    def __post_init__(self) -> None:
        for name in ("max_bytes", "max_commands", "max_json_depth"):
            if getattr(self, name) <= 0:
                raise ValueError(f"BatchLimits.{name} must be > 0")
