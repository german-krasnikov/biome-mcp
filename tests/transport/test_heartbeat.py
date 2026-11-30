"""Tests for HeartbeatMixin — engine-agnostic heartbeat/reconnect."""
from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, patch

import pytest

from biome_mcp.transport.heartbeat import HeartbeatMixin


class _FakeBridge(HeartbeatMixin):
    """Minimal concrete bridge for testing HeartbeatMixin in isolation."""

    _HEARTBEAT_STARTUP_GRACE_S = 30.0
    _HEARTBEAT_HARD_DEADLINE_S = 10.0
    _HB_BACKOFF_MIN_S = 0.5
    _HB_BACKOFF_MAX_S = 5.0

    def __init__(self):
        self._lock = asyncio.Lock()
        self._heartbeat_task = None
        self._heartbeat_interval = 15.0
        self._ping_failures = 0
        self._ping_stall_failures = 0
        self._counter = 0
        self._writer = None
        self._reader = None
        self._last_reconnect_at = 0.0
        self._last_contact_at = None
        self._reconnect_backoff = self._HB_BACKOFF_MIN_S
        self._reconnect_started_at = None
        self._hard_deadline_started_at = None
        self._dormant = False
        self._failed = False
        self._reconnect_calls = 0

    @property
    def connected(self) -> bool:
        return self._writer is not None

    def _is_dormant(self) -> bool:
        return self._dormant

    def _mark_failed(self) -> None:
        self._failed = True

    async def _reconnect(self) -> None:
        self._reconnect_calls += 1
        raise ConnectionError("test reconnect failure")

    async def _read_response(self, timeout: float = 5.0) -> dict:
        return {}


@pytest.mark.asyncio
async def test_start_heartbeat_creates_task():
    bridge = _FakeBridge()
    asyncio.get_running_loop()  # ensure loop exists
    bridge.start_heartbeat(interval=999.0)
    assert bridge._heartbeat_task is not None
    assert not bridge._heartbeat_task.done()
    bridge.stop_heartbeat()


@pytest.mark.asyncio
async def test_start_heartbeat_idempotent():
    bridge = _FakeBridge()
    bridge.start_heartbeat()
    task1 = bridge._heartbeat_task
    bridge.start_heartbeat()
    task2 = bridge._heartbeat_task
    assert task1 is task2  # same task, not restarted
    bridge.stop_heartbeat()


@pytest.mark.asyncio
async def test_stop_heartbeat_cancels_task():
    bridge = _FakeBridge()
    bridge.start_heartbeat()
    bridge.stop_heartbeat()
    assert bridge._heartbeat_task is None


def test_reconnect_cooldown_ok_initially():
    bridge = _FakeBridge()
    bridge._last_reconnect_at = 0.0
    bridge._reconnect_backoff = 5.0
    # At t=0, monotonic - 0 >= 5 is False — but initial _last_reconnect_at=0 is old enough
    assert bridge._reconnect_cooldown_ok() is True


def test_reconnect_cooldown_not_ok_just_attempted():
    bridge = _FakeBridge()
    bridge._last_reconnect_at = time.monotonic()
    bridge._reconnect_backoff = 60.0
    assert bridge._reconnect_cooldown_ok() is False


@pytest.mark.asyncio
async def test_tick_disconnected_dormant_returns_immediately():
    bridge = _FakeBridge()
    bridge._dormant = True
    # Should return without changing _failed or trying reconnect
    await bridge._tick_disconnected()
    assert not bridge._failed
    assert bridge._reconnect_calls == 0


@pytest.mark.asyncio
async def test_tick_disconnected_hard_deadline_marks_failed():
    bridge = _FakeBridge()
    bridge._dormant = False
    bridge._HEARTBEAT_HARD_DEADLINE_S = 0.0  # already expired
    with patch("time.monotonic", return_value=1000.0):
        bridge._hard_deadline_started_at = 999.0  # 1s ago > 0.0 deadline
        bridge._reconnect_started_at = 999.0
        # Mock sleep to skip actual waiting
        with patch("asyncio.sleep", new_callable=AsyncMock):
            await bridge._tick_disconnected()
    assert bridge._failed
