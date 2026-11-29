"""CommandDescriptor — engine-agnostic tool contract."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class CommandEffect(StrEnum):  # dsl/models/command-effect.data-contract
    READ = "read"
    WRITE = "write"
    IDEMPOTENT_WRITE = "idempotent_write"


@dataclass(frozen=True)
class ParamSpec:  # dsl/models/param-spec.data-contract
    name: str
    param_type: type
    required: bool = True
    default: Any = None
    description: str = ""


@dataclass(frozen=True)
class CommandDescriptor:  # dsl/models/command-descriptor.data-contract
    name: str
    namespace: str
    summary: str
    params: tuple[ParamSpec, ...]
    effect: CommandEffect = CommandEffect.READ
    batchable: bool = True
    requires: frozenset[str] = frozenset()
    blast_radius: int = 0
    timeout_ms: int = 30_000
