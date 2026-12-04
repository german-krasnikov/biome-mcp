"""Batch executor tests — variable binding via StepContext."""

from __future__ import annotations

import pytest

from biome_mcp.batch.executor import (
    BatchExecutor,
    OnError,
    resolve_ref,
)
from biome_mcp.batch.parser import parse_batch
from biome_mcp.errors import BiomeError
from biome_mcp.models.result import CommandResult


async def _make_handler(results: dict[str, CommandResult]):
    """Create a fake handler that returns pre-defined results by command name."""
    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        if name not in results:
            return CommandResult.error("E_NOT_FOUND", f"unknown: {name}")
        return results[name]
    return handler


@pytest.mark.asyncio
async def test_simple_sequence():
    handler = await _make_handler({
        "scene.inspect": CommandResult.ok("42 objects", data={"count": 42}),
        "scene.create": CommandResult.ok("created"),
    })
    doc = parse_batch("scene.inspect path=/Game\nscene.create name=obj")
    results = await BatchExecutor(handler).run(doc)
    assert len(results) == 2
    assert results[0].result.text == "42 objects"
    assert results[1].result.text == "created"


@pytest.mark.asyncio
async def test_variable_binding_full_ref():
    """$step_id resolves to entire result.data."""
    handler = await _make_handler({
        "get_config": CommandResult.ok("got", data={"port": 8080, "host": "localhost"}),
        "use_config": CommandResult.ok("used"),
    })
    doc = parse_batch("step1: get_config\nuse_config cfg=$step1")
    exec = BatchExecutor(handler)
    results = await exec.run(doc)
    assert results[1].resolved_args["cfg"] == {"port": 8080, "host": "localhost"}


@pytest.mark.asyncio
async def test_variable_binding_field_ref():
    """$step_id.field resolves to result.data[field]."""
    handler = await _make_handler({
        "get_info": CommandResult.ok("got", data={"name": "Player", "id": 7}),
        "use_info": CommandResult.ok("used"),
    })
    doc = parse_batch("info: get_info\nuse_info target=$info.name count=$info.id")
    exec = BatchExecutor(handler)
    results = await exec.run(doc)
    assert results[1].resolved_args["target"] == "Player"
    assert results[1].resolved_args["count"] == 7


@pytest.mark.asyncio
async def test_stop_on_error_default():
    """Default on_error=stop: abort after first failure."""
    call_count = 0
    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        nonlocal call_count
        call_count += 1
        if name == "fail_cmd":
            return CommandResult.error("E_FAIL", "boom")
        return CommandResult.ok("ok")

    doc = parse_batch("fail_cmd\nscene.inspect")
    results = await BatchExecutor(handler).run(doc)
    assert len(results) == 1
    assert call_count == 1


@pytest.mark.asyncio
async def test_continue_on_error():
    """on_error=continue: execute all steps despite failures."""
    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        if name == "fail_cmd":
            return CommandResult.error("E_FAIL", "boom")
        return CommandResult.ok("ok")

    doc = parse_batch("fail_cmd\nscene.inspect")
    results = await BatchExecutor(handler, on_error=OnError.CONTINUE).run(doc)
    assert len(results) == 2


@pytest.mark.asyncio
async def test_ref_to_missing_step_raises():
    """Reference to non-existent step_id raises BiomeError."""
    handler = await _make_handler({"cmd": CommandResult.ok("ok")})
    doc = parse_batch("cmd val=$nonexistent.field")
    with pytest.raises(BiomeError):
        await BatchExecutor(handler).run(doc)


@pytest.mark.asyncio
async def test_ref_to_missing_field_raises():
    """Reference to missing field in data raises BiomeError."""
    handler = await _make_handler({
        "get": CommandResult.ok("ok", data={"a": 1}),
        "use": CommandResult.ok("ok"),
    })
    doc = parse_batch("s: get\nuse val=$s.nonexistent")
    with pytest.raises(BiomeError):
        await BatchExecutor(handler).run(doc)


@pytest.mark.asyncio
async def test_ref_to_none_data_raises():
    """Reference to step with data=None raises BiomeError."""
    handler = await _make_handler({
        "get": CommandResult.ok("ok"),  # data=None
        "use": CommandResult.ok("ok"),
    })
    doc = parse_batch("s: get\nuse val=$s.field")
    with pytest.raises(BiomeError):
        await BatchExecutor(handler).run(doc)


def test_resolve_ref_simple():
    ctx = {"s1": {"name": "Player"}}
    assert resolve_ref("s1", "name", ctx) == "Player"


def test_resolve_ref_whole():
    ctx = {"s1": {"a": 1, "b": 2}}
    assert resolve_ref("s1", None, ctx) == {"a": 1, "b": 2}


@pytest.mark.asyncio
async def test_progress_callback():
    """ProgressCallback fires after each step with correct step/total."""
    progress_log: list[tuple[int, int, str]] = []

    class Tracker:
        async def on_step(self, step, total, step_id, result):
            progress_log.append((step, total, step_id))

    handler = await _make_handler({
        "cmd_a": CommandResult.ok("a"),
        "cmd_b": CommandResult.ok("b"),
        "cmd_c": CommandResult.ok("c"),
    })
    doc = parse_batch("cmd_a\ncmd_b\ncmd_c")
    await BatchExecutor(handler, on_progress=Tracker()).run(doc)
    assert progress_log == [(1, 3, "s1"), (2, 3, "s2"), (3, 3, "s3")]


@pytest.mark.asyncio
async def test_progress_callback_on_early_stop():
    """Progress fires for executed steps only, not skipped ones."""
    progress_log: list[int] = []

    class Tracker:
        async def on_step(self, step, total, step_id, result):
            progress_log.append(step)

    async def handler(name, args):
        return CommandResult.error("E", "fail")

    doc = parse_batch("fail_cmd\nskipped_cmd")
    await BatchExecutor(handler, on_progress=Tracker()).run(doc)
    assert progress_log == [1]


@pytest.mark.asyncio
async def test_per_step_on_error_skip():
    """Per-step on_error=skip: skip failed step, continue batch."""
    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        if name == "fail_cmd":
            return CommandResult.error("E_FAIL", "boom")
        return CommandResult.ok("ok")

    # on_error=skip on the failing step, batch default is STOP
    doc = parse_batch("fail_cmd on_error=skip\nscene.inspect")
    results = await BatchExecutor(handler).run(doc)
    assert len(results) == 2
    assert results[0].result.status.value == "failed"
    assert results[1].result.text == "ok"


@pytest.mark.asyncio
async def test_per_step_on_error_retry():
    """Per-step on_error=retry: retry once on failure."""
    call_count = 0

    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        nonlocal call_count
        call_count += 1
        if name == "flaky" and call_count == 1:
            return CommandResult.error("E_FLAKY", "transient")
        return CommandResult.ok("ok")

    doc = parse_batch("flaky on_error=retry\nscene.inspect")
    results = await BatchExecutor(handler).run(doc)
    assert len(results) == 2
    assert results[0].result.status.value == "ok"
    assert call_count == 3  # flaky(fail) + flaky(ok) + scene.inspect


@pytest.mark.asyncio
async def test_per_step_on_error_retry_exhaust_falls_to_batch():
    """Retry exhausted falls back to batch-level on_error."""
    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        if name == "fail_cmd":
            return CommandResult.error("E_FAIL", "boom")
        return CommandResult.ok("ok")

    # Batch default STOP → should stop after retry exhausted
    doc = parse_batch("fail_cmd on_error=retry\nscene.inspect")
    results = await BatchExecutor(handler).run(doc)
    assert len(results) == 1
    assert results[0].result.status.value == "failed"

    # Batch default CONTINUE → should continue after retry exhausted
    doc2 = parse_batch("fail_cmd on_error=retry\nscene.inspect")
    results2 = await BatchExecutor(handler, on_error=OnError.CONTINUE).run(doc2)
    assert len(results2) == 2


@pytest.mark.asyncio
async def test_batch_metrics_counts():
    """BatchMetrics tracks ok/failed/skipped/retried counts."""
    flaky_calls = 0

    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        nonlocal flaky_calls
        if name == "fail_cmd":
            return CommandResult.error("E_FAIL", "boom")
        if name == "flaky":
            flaky_calls += 1
            if flaky_calls == 1:
                return CommandResult.error("E_FLAKY", "transient")
        return CommandResult.ok("ok")

    doc = parse_batch(
        "fail_cmd on_error=skip\nflaky on_error=retry\nscene.inspect"
    )
    exec_ = BatchExecutor(handler, on_error=OnError.CONTINUE)
    await exec_.run(doc)
    m = exec_.last_metrics
    assert m is not None
    assert m.total_steps == 3
    assert m.ok_steps == 2
    assert m.failed_steps == 1
    assert m.skipped_steps == 1
    assert m.retried_steps == 1


@pytest.mark.asyncio
async def test_batch_metrics_round_trips_saved():
    """Each executed step after the first saves a client call."""
    handler = await _make_handler({
        "a": CommandResult.ok("ok"),
        "b": CommandResult.ok("ok"),
        "c": CommandResult.ok("ok"),
    })
    doc = parse_batch("a\nb\nc")
    exec_ = BatchExecutor(handler)
    await exec_.run(doc)
    m = exec_.last_metrics
    assert m is not None
    assert m.round_trips_saved == 2

    # Single step
    doc1 = parse_batch("a")
    exec2 = BatchExecutor(handler)
    await exec2.run(doc1)
    assert exec2.last_metrics.round_trips_saved == 0


@pytest.mark.asyncio
async def test_on_error_arg_not_passed_to_handler():
    """on_error reserved arg is stripped before reaching handler."""
    received_args: dict[str, object] = {}

    async def handler(name: str, args: dict[str, object]) -> CommandResult:
        received_args.update(args)
        return CommandResult.ok("ok")

    doc = parse_batch("cmd on_error=skip foo=bar")
    await BatchExecutor(handler).run(doc)
    assert "on_error" not in received_args
    assert received_args["foo"] == "bar"


async def test_aborted_batch_only_counts_executed_steps_as_saved_calls():
    handler = await _make_handler({"fail": CommandResult.error("E", "failed")})
    executor = BatchExecutor(handler)
    await executor.run(parse_batch("fail\na\nb"))
    assert executor.last_metrics.total_steps == 3
    assert executor.last_metrics.round_trips_saved == 0
