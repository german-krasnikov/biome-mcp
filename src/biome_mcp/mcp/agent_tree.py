"""Native tree read defaults shared by direct and batched compact dispatch."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

TREE_TOOLS = frozenset({"get_scene_tree", "get_world_tree"})


def add_tree_defaults(arguments: dict, supported: dict[str, Any], limit: int) -> None:
    if "format" in supported:
        arguments.setdefault("format", "text")
    if "max_nodes" in supported:
        arguments.setdefault("max_nodes", limit)
    if arguments.get("format") == "text" and "include_ids" in supported:
        arguments.setdefault("include_ids", True)


async def normalize_batch_trees(
    arguments: dict,
    tool_arguments: Callable[[str], Awaitable[dict[str, Any]]],
    limit: int,
) -> None:
    """Apply tree defaults to registered batch rows, leaving validation to the adapter."""
    batch_args = await tool_arguments("execute_batch")
    tree_capabilities: dict[str, dict[str, Any]] = {}

    async def normalize_rows(rows: Any, field: str) -> tuple[Any, bool]:
        # Some execute_batch tools serialize their array. Leave line scripts
        # and malformed inputs to the adapter that owns that contract.
        encoded = field == "commands" and isinstance(rows, str)
        if encoded:
            try:
                rows = json.loads(rows)
            except (ValueError, RecursionError):
                return rows, False
        if not isinstance(rows, list):
            return rows, False

        normalized = []
        changed = False
        for row in rows:
            step = {"cmd": row} if field == "ops" and isinstance(row, str) else row
            name = step.get("cmd") if isinstance(step, dict) else None
            if isinstance(name, str) and (name in TREE_TOOLS or name == "execute_batch"):
                # The ops contract also allows flat object rows and bare names.
                flat = field == "ops" and isinstance(row, dict) and "args" not in row
                supplied = step if flat else step.get("args", {})
                if isinstance(supplied, dict):
                    defaults = dict(supplied)
                    if name == "execute_batch":
                        # The nested batch has the same row contract as its parent.
                        nested, row_changed = await normalize_rows(defaults.get(field), field)
                        if row_changed:
                            defaults[field] = nested
                    else:
                        if name not in tree_capabilities:
                            tree_capabilities[name] = await tool_arguments(name)
                        supported = tree_capabilities[name]
                        add_tree_defaults(defaults, supported, limit)
                        if "include_ids" in supported:
                            defaults.setdefault("include_ids", True)
                        row_changed = defaults != supplied
                    if row_changed:
                        row = defaults if flat else {**step, "args": defaults}
                        changed = True
            normalized.append(row)
        if changed and encoded:
            try:
                return json.dumps(
                    normalized, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                ), True
            except (ValueError, RecursionError):
                return rows, False
        return normalized, changed

    for field in ("commands", "ops"):
        if field not in batch_args:
            continue
        normalized, changed = await normalize_rows(arguments.get(field), field)
        if changed:
            arguments[field] = normalized
