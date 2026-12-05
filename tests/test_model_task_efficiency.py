import json
import signal

from tests.model_task_efficiency import host_failure
from tests.model_task_scoring import score_trace, summarize

USAGE = {
    "input_tokens": 70,
    "cached_input_tokens": 40,
    "output_tokens": 10,
    "cache_write_input_tokens": 0,
}
IDS = {"ids": ["north", "south"]}
RENAMED = {"id": "beacon-d285aa", "name": "Pilot Light"}


def call(tool, data, *, arguments=None, failed=False, ident="call"):
    result = {"content": [{"text": json.dumps(data)}], "isError": failed}
    return {
        "type": "item.completed",
        "item": {
            "id": ident,
            "type": "mcp_tool_call",
            "server": "engine",
            "tool": tool,
            "status": "completed",
            "arguments": arguments or {},
            "result": result,
        },
    }


def score(events, answer, expected=IDS, task="read", *, complete=True, code=0):
    if complete:
        events = [*events, {"type": "turn.completed", "usage": USAGE}]
    return score_trace(map(json.dumps, events), json.dumps(answer), expected, task, code)


def test_kpi_counts_failed_attempts_and_cache_reads_once():
    completed = call(
        "read_game_tool",
        {"objects": [{"id": ident, "parent_id": "tower"} for ident in IDS["ids"]]},
        arguments={"tool": "get_world_tree"},
    )
    started = {**completed, "type": "item.started"}
    passed = score([started, completed], IDS)
    wrong = score([started, completed], {})
    assert passed["success"] and not wrong["success"]
    assert passed["engine_calls"] == ["get_world_tree"]
    report = summarize([wrong, passed])
    assert report["tokens_per_success"] == 160
    assert report["usage"]["cached_input_tokens"] == 80
    assert summarize([wrong])["tokens_per_success"] is None
    interrupted = score([started], IDS, complete=False, code=-1)
    assert interrupted["engine_calls"] == ["get_world_tree"]
    assert interrupted["tool_errors"] == 1
    assert summarize([passed, interrupted])["tokens_per_success"] is None


def test_read_requires_exact_tree_relationships_in_successful_result():
    correct = {"objects": [{"id": ident, "parent_id": "tower"} for ident in IDS["ids"]]}
    wrong = {"objects": [{"id": ident, "parent_id": "other"} for ident in IDS["ids"]]}
    assert not score([call("tool_help", correct)], IDS)["success"]
    assert not score([call("get_world_tree", correct, failed=True)], IDS)["success"]
    assert not score([call("get_world_tree", wrong)], IDS)["success"]
    assert not score([call("get_world_tree", IDS)], IDS)["success"]
    native = {
        "text": '3D world [4 objects]\n"Tower" [tower]\n  "North" [north]\n'
        '    "Grandchild" [south]\n  "South" [south]'
    }
    assert score([call("get_world_tree", native)], IDS)["success"]
    native["text"] = native["text"].removesuffix('\n  "South" [south]')
    assert not score([call("get_world_tree", native)], IDS)["success"]


def test_edit_requires_rename_and_separate_read_with_id_and_name():
    rename = call("rename_world_object", RENAMED, arguments=RENAMED)
    read = call("inspect_world_object", RENAMED)
    tree = call("get_world_tree", {"objects": [RENAMED]})
    for events in [[], [rename], [read, rename], [rename, call("tool_help", RENAMED)]]:
        assert not score(events, RENAMED, RENAMED, "edit")["success"]
    wrong_id = call("inspect_world_object", {**RENAMED, "id": "another-beacon"})
    assert not score([rename, wrong_id], RENAMED, RENAMED, "edit")["success"]
    assert score([rename, read], RENAMED, RENAMED, "edit")["success"]
    assert score([rename, tree], RENAMED, RENAMED, "edit")["success"]
    batch = call("edit_game_tool", {}, arguments={"tool": "execute_batch"})
    assert not score([rename, read, batch], RENAMED, RENAMED, "edit")["success"]


def test_read_started_before_rename_does_not_count_as_read_back():
    rename = call("rename_world_object", RENAMED, arguments=RENAMED, ident="rename")
    read = call("inspect_world_object", RENAMED, ident="read")
    started = {**read, "type": "item.started"}
    assert not score([started, rename, read], RENAMED, RENAMED, "edit")["success"]
    assert score([rename, started, read], RENAMED, RENAMED, "edit")["success"]


def test_bad_event_preserves_known_usage_but_fails_attempt():
    malformed = ["stray output", "{}", '{"type":"item.completed","item":null}']
    complete = json.dumps({"type": "turn.completed", "usage": USAGE})
    result = score_trace([*malformed, complete], "{}", IDS, "read", 0)
    assert result["usage"] == {**USAGE, "uncached_input_tokens": 30}
    assert not result["success"]


def test_read_accepts_disjoint_pages_and_targeted_inspections_with_parent_evidence():
    page = call(
        "get_world_tree",
        {"text": '3D children [2 objects]\n"North" [north]'},
        arguments={"root_id": "tower", "children_only": True, "page_size": 1},
    )
    another_page = call(
        "read_game_tool",
        {"objects": [{"id": "south", "parent_id": "tower"}]},
        arguments={"tool": "get_world_tree", "args": {"children_only": True, "root_id": "tower"}},
    )
    inspection = call("inspect_world_object", {"id": "south", "parent_id": "tower"})
    assert not score([page], IDS)["success"]
    assert score([page, another_page], IDS)["success"]
    assert score([page, inspection], IDS)["success"]


def test_host_failure_reports_only_sanitized_diagnostic_classes():
    assert host_failure(0, b"", b"warning") is None
    assert host_failure(-1, b"", b"") == "host_timeout"
    assert host_failure(-signal.SIGTERM, b"", b"") == "SIGTERM"
    assert host_failure(1, b"", b"MCP startup timed out after 10 seconds") == "mcp_startup_timeout"
    assert host_failure(1, b"429 Too Many Requests", b"private detail") == "rate_limited"
    assert host_failure(1, b"", b"some unclassified private detail") == "host_failed"
