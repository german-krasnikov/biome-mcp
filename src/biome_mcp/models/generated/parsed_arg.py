# Generated from dsl/models/parsed-arg.data-contract
# source-sha256=37ccc24e9a165005a1e30d91b7337896f8224254638a636ff6a2239de2fe86f5
# Edit the source, then run biome generate.

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class LexicalKind(StrEnum):
    BARE = "bare"
    QUOTED = "quoted"
    BOOLEAN = "boolean"
    NULL = "null"
    NUMBER = "number"
    JSON_LITERAL = "json_literal"
    REF = "ref"


@dataclass(frozen=True, slots=True, kw_only=True)
class ParsedArg:
    key: str
    kind: LexicalKind
    raw: str
    value: Any
