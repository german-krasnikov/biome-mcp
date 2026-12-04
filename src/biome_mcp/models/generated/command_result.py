# Generated from dsl/models/command-result.data-contract
# source-sha256=81a4ac3b6cd019abdf4653d0ef5aae03c5a14c820ce8f48a9a14a23ff8cd6381
# Edit the source, then run biome generate.

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class CommandStatus(StrEnum):
    OK = "ok"
    INVALID_ARGS = "invalid_args"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    PENDING_INPUT = "pending_input"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True, kw_only=True)
class ResourceRef:
    uri: str
    name: str
    mime_type: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CommandResult:
    status: CommandStatus
    text: str
    data: Any | None
    complete: bool
    error_code: str | None
    resource_links: tuple[ResourceRef, ...]
    hint: str | None
