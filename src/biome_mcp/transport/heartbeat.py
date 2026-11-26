"""HeartbeatMixin — engine-agnostic reconnect loop and liveness ping."""
import asyncio
import json
import random
import time

from biome_mcp.transport.framing import frame_write


class HeartbeatMixin:
    """Heartbeat and reconnect helpers. Mix into an engine-specific bridge.

    Subclass must implement:
      - connected: bool property
      - _reconnect() -> Awaitable[None]
      - _read_response(timeout) -> Awaitable[dict]
      - _is_dormant() -> bool
      - _mark_failed() -> None

    Subclass must initialize these attributes:
      _lock, _heartbeat_task, _heartbeat_interval, _ping_failures,
      _ping_stall_failures, _counter, _writer, _reader,
      _last_reconnect_at, _reconnect_backoff,
      _reconnect_started_at, _hard_deadline_started_at, _last_contact_at

    Override class-level timing constants as needed:
      _HEARTBEAT_STARTUP_GRACE_S, _HEARTBEAT_HARD_DEADLINE_S,
      _HB_BACKOFF_MIN_S, _HB_BACKOFF_MAX_S
    """

    _HEARTBEAT_STARTUP_GRACE_S: float = 30.0
    _HEARTBEAT_HARD_DEADLINE_S: float = 150.0
    _HB_BACKOFF_MIN_S: float = 0.5
    _HB_BACKOFF_MAX_S: float = 30.0

    def start_heartbeat(self, interval: float = 15.0) -> None:
        if self._heartbeat_task is not None and not self._heartbeat_task.done():
            return
        self._heartbeat_interval = interval
        self._heartbeat_task = asyncio.get_running_loop().create_task(
            self._heartbeat_loop(interval)
        )

    def stop_heartbeat(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None

    async def _heartbeat_loop(self, interval: float) -> None:
        while True:
            try:
                await self._heartbeat_tick(interval)
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5.0)

    async def _heartbeat_tick(self, interval: float) -> None:
        if not self.connected:
            await self._tick_disconnected()
            return
        await asyncio.sleep(interval)
        if self._lock.locked():
            return
        try:
            await self._raw_ping(timeout=5.0)
            self._ping_failures = 0
            self._ping_stall_failures = 0
        except TimeoutError:
            self._ping_failures += 1
            if self._ping_failures >= 3:
                async with self._lock:
                    await self.close()
                self._ping_failures = 0
        except Exception:
            async with self._lock:
                await self.close()
            self._ping_failures = 0

    async def _tick_disconnected(self) -> None:
        if self._is_dormant():
            return
        if self._reconnect_started_at is None:
            self._reconnect_started_at = time.monotonic()
        if self._hard_deadline_started_at is None:
            self._hard_deadline_started_at = time.monotonic()

        await asyncio.sleep(self._HB_BACKOFF_MIN_S)

        hard_elapsed = time.monotonic() - self._hard_deadline_started_at
        if hard_elapsed > self._HEARTBEAT_HARD_DEADLINE_S:
            self._mark_failed()
            return

        elapsed = time.monotonic() - self._reconnect_started_at
        if elapsed > self._HEARTBEAT_STARTUP_GRACE_S:
            self._mark_failed()
            return

        await self._try_reconnect()

    async def _try_reconnect(self) -> None:
        if not self._reconnect_cooldown_ok():
            return
        self._last_reconnect_at = time.monotonic()
        async with self._lock:
            if self.connected:
                return
            try:
                await self._reconnect()
                self._ping_failures = 0
                self._reconnect_backoff = self._HB_BACKOFF_MIN_S
            except Exception:
                self._reconnect_backoff = min(
                    self._reconnect_backoff * 2 * (1.0 + random.uniform(-0.1, 0.1)),
                    self._HB_BACKOFF_MAX_S,
                )

    def _reconnect_cooldown_ok(self) -> bool:
        return (time.monotonic() - self._last_reconnect_at) >= self._reconnect_backoff

    async def _raw_ping(self, timeout: float = 5.0) -> None:
        async with self._lock:
            if not self.connected:
                raise ConnectionError("Not connected")
            self._counter += 1
            ping_id = f"hb{self._counter:04x}"
            payload = json.dumps(
                {"id": ping_id, "cmd": "ping", "args": {}}, ensure_ascii=False
            ).encode("utf-8")
            frame_write(self._writer, payload)
            await self._writer.drain()
            resp = await self._read_response(timeout=timeout)
            if resp.get("id") != ping_id:
                raise ConnectionError(f"Heartbeat ID mismatch: {resp.get('id')} != {ping_id}")
            self._last_contact_at = time.monotonic()
