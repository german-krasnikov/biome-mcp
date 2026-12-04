"""Score Codex task traces using verified engine read and edit evidence."""

import json
import re

USAGE_FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens")
READS = {"get_world_tree", "inspect_world_object"}
DISCOVERY = {"discover_tools", "tool_help"}
RENAME = "rename_world_object"


def read_payload(result):
    """Unpack full MCP results and the compact text or JSON content block."""
    data = result.get("structuredContent") or result.get("structured_content")
    if not isinstance(data, dict):
        content = result.get("content") or []
        if (
            not isinstance(content, list)
            or len(content) != 1
            or not isinstance(content[0], dict)
            or not isinstance(content[0].get("text"), str)
        ):
            return {}
        raw = content[0]["text"]
        try:
            data = json.loads(raw)
        except ValueError:
            return {"text": raw}
    if not isinstance(data, dict):
        return {}
    if "etag" in data and isinstance(data.get("result"), dict):
        return data["result"]
    return data


def tree_rows(data, arguments):
    if isinstance(data.get("objects"), list):
        return [r for r in data["objects"] if isinstance(r, dict)]
    rows = []
    ancestors = {}
    content = data.get("text")
    if not isinstance(content, str):
        return rows
    for line in content.splitlines():
        match = re.fullmatch(r'( *)("(?:[^"\\]|\\.)*") \[([^\]]+)\]', line)
        if not match:
            continue
        spaces, name, ident = match.groups()
        depth = len(spaces) // 2
        parent = ancestors.get(depth - 1)
        if depth == 0 and arguments.get("children_only"):
            parent = arguments.get("root_id")
        rows.append({"id": ident, "name": json.loads(name), "parent_id": parent})
        ancestors[depth] = ident
    return rows


def read_object_rows(tool, result, arguments):
    data = read_payload(result)
    if tool == "get_world_tree":
        return tree_rows(data, arguments)
    if isinstance(data.get("id"), str):
        return [data]
    content = data.get("text")
    if not isinstance(content, str):
        return []
    return [
        dict(
            match.groups()
            for line in content.splitlines()
            if (match := re.fullmatch(r"(id|name|parent_id): (.+)", line))
        )
    ]


def parse_answer(answer):
    answer = answer.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", answer, re.DOTALL)
    try:
        return json.loads(fenced[1] if fenced else answer)
    except ValueError:
        return None


def score_trace(lines, answer, expected, task, returncode):
    """Use completed host events once. Cache reads are already part of input."""
    usage = {}
    calls = []
    pending = {}
    other_actions = []
    tool_errors = 0
    observed = False
    observed_ids = set()
    rename_sequence = 0
    completed = 0
    allowed = READS | DISCOVERY | ({RENAME} if task == "edit" else set())
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            other_actions.append("invalid_host_event")
            continue
        kind = event.get("type") if isinstance(event, dict) else None
        if not isinstance(kind, str):
            other_actions.append("invalid_host_event")
            continue
        if kind == "turn.completed":
            completed += 1
            usage = event.get("usage")
            if not isinstance(usage, dict):
                usage = {}
        if kind not in {"item.started", "item.completed"}:
            continue
        item = event.get("item")
        if not isinstance(item, dict) or not isinstance(item.get("type"), str):
            other_actions.append("invalid_host_item")
            continue
        item_type = item["type"]
        if item_type == "mcp_tool_call" and item.get("server") == "engine":
            tool = item.get("tool")
            if not isinstance(tool, str):
                other_actions.append("invalid_tool_call")
                continue
            arguments = item.get("arguments") or {}
            if not isinstance(arguments, dict):
                other_actions.append("invalid_tool_call")
                continue
            effective = tool
            if tool in {"read_game_tool", "edit_game_tool"}:
                effective = arguments.get("tool", tool)
                arguments = arguments.get("args") or {}
            if not isinstance(effective, str) or not isinstance(arguments, dict):
                other_actions.append("invalid_tool_call")
                continue
            if kind == "item.started":
                if "id" in item:
                    pending[item["id"]] = (effective, rename_sequence)
                continue
            _, started_after = pending.pop(item.get("id"), (effective, rename_sequence))
            calls.append(effective)
            if effective not in allowed:
                other_actions.append(effective)
            failed = bool(item.get("error")) or item.get("status") != "completed"
            result = item.get("result") or {}
            failed |= not isinstance(result, dict) or bool(
                result.get("isError") or result.get("is_error")
            )
            tool_errors += int(failed)
            if failed:
                continue
            if effective == RENAME and task == "edit":
                if (
                    arguments.get("id") != expected["id"]
                    or arguments.get("name") != expected["name"]
                ):
                    other_actions.append("unexpected_rename")
                else:
                    rename_sequence += 1
                    observed = False
            if effective in READS and (
                task == "read" or (rename_sequence and started_after == rename_sequence)
            ):
                rows = read_object_rows(effective, result, arguments)
                if task == "read":
                    observed_ids.update(
                        row["id"]
                        for row in rows
                        if row.get("parent_id") == "tower" and isinstance(row.get("id"), str)
                    )
                else:
                    observed |= any(
                        all(row.get(key) == value for key, value in expected.items())
                        for row in rows
                    )
        elif item_type not in {"agent_message", "reasoning", "todo_list", "tool_search"}:
            if kind == "item.completed":
                other_actions.append(item_type)
            elif "id" in item:
                pending[item["id"]] = (item_type, rename_sequence)
    actual = parse_answer(answer)
    if task == "read":
        ids = actual.get("ids") if isinstance(actual, dict) and actual.keys() == {"ids"} else None
        correct = isinstance(ids, list) and all(isinstance(i, str) for i in ids)
        correct = correct and sorted(ids) == sorted(expected["ids"])
        observed = bool(expected["ids"]) and observed_ids == set(expected["ids"])
    else:
        correct = actual == expected
    known_usage = completed == 1 and all(type(usage.get(k)) is int for k in USAGE_FIELDS[:2])
    return {
        "success": bool(
            completed == 1
            and returncode == 0
            and correct
            and observed
            and not pending
            and not other_actions
        ),
        "answer_correct": bool(correct),
        "verified_read": observed,
        "usage": {key: usage.get(key) for key in USAGE_FIELDS} if known_usage else None,
        "engine_calls": calls + [tool for tool, _ in pending.values()],
        "tool_errors": tool_errors + len(pending),
        "other_actions": other_actions,
        "exit_code": returncode,
    }


def summarize(runs):
    wins = sum(r["success"] for r in runs)
    complete = all(r["usage"] is not None for r in runs)
    totals = {}
    for key in USAGE_FIELDS:
        values = [r["usage"].get(key) if r["usage"] else None for r in runs]
        totals[key] = sum(values) if all(type(v) is int for v in values) else None
    per_win = (
        (totals["input_tokens"] + totals["output_tokens"]) / wins if wins and complete else None
    )
    return {"runs": len(runs), "successes": wins, "usage": totals, "tokens_per_success": per_win}
