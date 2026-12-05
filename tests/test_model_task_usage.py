from tests.model_task_usage import read_turn_usage, summarize


def attempt(success, input_tokens, output_tokens, task=0, **extra):
    return {
        "success": success,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens, **extra},
        "task": task,
    }


def test_retry_and_duplicates_count_all_attempts_but_only_one_task():
    failed = attempt(False, 30, 2, cached_input_tokens=20)
    passed = attempt(True, 80, 4, cached_input_tokens=70)
    stats = summarize([failed, passed], task_key="task")
    assert stats["runs"] == 2
    assert stats["successes"] == 1
    assert stats["usage"]["cached_input_tokens"] == 90
    assert stats["tokens_per_success"] == 116
    assert summarize([failed, passed, passed], task_key="task")["tokens_per_success"] == 200


def test_missing_or_invalid_usage_is_unknown_and_does_not_change_success_count():
    passed = attempt(True, 80, 4)
    for missing in (None, {}, {"input_tokens": True}, {"input_tokens": -1}):
        stats = summarize([passed, {"success": False, "usage": missing}])
        assert stats["usage"]["input_tokens"] is None
        assert stats["successes"] == 1
        assert stats["attempts_with_unknown_usage"] == 1
        assert stats["tokens_per_success"] is None
    assert summarize([{"success": True, "usage": None}])["successes"] == 1
    assert summarize([])["tokens_per_success"] is None


def test_turn_usage_requires_one_completed_turn_and_does_not_invent_cache_counts():
    usage = {"input_tokens": 70, "output_tokens": 10}
    normalized = read_turn_usage([usage])
    assert normalized["input_tokens"] == 70
    assert normalized["cached_input_tokens"] is None
    for invalid in ([], [usage, usage], [None], [False]):
        assert read_turn_usage(invalid) is None
