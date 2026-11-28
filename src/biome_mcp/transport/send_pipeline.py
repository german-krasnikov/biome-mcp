"""SendPipelineMixin — serial queue, send-with-retry, and frame reading.

Shared across engine MCPs. Engine bridges mix this in and set:
  self._max_retries: int
  self._session_timeout: float
  self._backoff_min_s: float
  self._backoff_max_s: float
  self._max_frame_bytes: int
  self._port: int
  self._lock: asyncio.Lock
  self._send_queue: asyncio.Queue
  self._queue_consumer_task: asyncio.Task | None
  self._counter: int
  self._ledger: CommandLedger
  self._state: BridgeState
  self._writer: asyncio.StreamWriter
  self._reader: asyncio.StreamReader
  self._last_contact_at: float
  self._first_failure_ts: float | None
  self._last_reconnect_at: float
  self._reconnect_backoff: float
  self.connected: bool (property)
  async self._reconnect(fire_callbacks=False)
  async self.close()
  self._is_retry_safe(cmd: str) -> bool
"""
import asyncio
import json
import random
import time
import uuid

from biome_mcp.transport.framing import frame_read_with_timeout, frame_write
from biome_mcp.transport.ledger import CommandStatus, DeliveryState
from biome_mcp.transport.state import BridgeState


class SendPipelineMixin:
    """Serial send queue and retry logic. Mixed into engine-specific bridges."""

    async def send(self, cmd: str, args: dict, timeout: float = 30.0) -> dict:
        if self._state == BridgeState.FAILED:
            if not self._reconnect_cooldown_ok():
                raise ConnectionError("Reconnect cooldown active — retry in a moment")
            self._last_reconnect_at = time.monotonic()
            try:
                async with self._lock:
                    await self._reconnect(fire_callbacks=False)
            except Exception:
                raise ConnectionError(self._describe_failure(cmd)) from None

        self._counter += 1
        msg_id = f"{self._counter:04x}"
        operation_id = str(uuid.uuid4())
        self._ledger.record(operation_id, CommandStatus.SENT)

        payload = json.dumps(
            {"id": msg_id, "cmd": cmd, "args": args, "op_id": operation_id},
            ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")
        if len(payload) > self._max_frame_bytes:
            raise ConnectionError(f"Outbound payload too large: {len(payload)} bytes")

        session_deadline = time.monotonic() + self._session_timeout
        future: asyncio.Future = asyncio.get_running_loop().create_future()

        if self._queue_consumer_task is None or self._queue_consumer_task.done():
            self._queue_consumer_task = asyncio.create_task(self._queue_consumer())

        await self._send_queue.put(
            (cmd, payload, msg_id, timeout, session_deadline, operation_id, future)
        )
        try:
            return await future
        except asyncio.CancelledError:
            await self.close()
            raise

    async def _queue_consumer(self) -> None:
        while True:
            try:
                cmd, payload, msg_id, timeout, deadline, op_id, future = (
                    await self._send_queue.get()
                )
            except asyncio.CancelledError:
                raise
            try:
                result = await self._send_with_retry(
                    cmd, payload, msg_id, timeout, deadline, op_id
                )
                self._ledger.record(op_id, CommandStatus.COMPLETED, result)
                self._last_contact_at = time.monotonic()
                if not future.done():
                    future.set_result(result)
            except asyncio.CancelledError:
                if not future.done():
                    future.cancel()
                raise
            except Exception as exc:
                if not future.done():
                    future.set_exception(exc)
            finally:
                self._send_queue.task_done()

    async def _send_with_retry(
        self, cmd: str, payload: bytes, msg_id: str,
        timeout: float, session_deadline: float, op_id: str = ""
    ) -> dict:
        attempt = 0
        delivery = DeliveryState.UNSENT

        while attempt <= self._max_retries:
            if time.monotonic() > session_deadline:
                raise TimeoutError(
                    f"Session deadline ({self._session_timeout}s) exceeded"
                )

            delivery = DeliveryState.UNSENT
            try:
                async with self._lock:
                    if not self.connected:
                        if self._state == BridgeState.DORMANT:
                            self._state = BridgeState.WAKING
                        self._last_reconnect_at = time.monotonic()
                        await self._reconnect(fire_callbacks=False)
                    frame_write(self._writer, payload)
                    delivery = DeliveryState.SENT
                    self._ledger.record(op_id, CommandStatus.ACCEPTED)
                    await self._writer.drain()
                    result = await self._read_response(timeout=timeout)
            except (OSError, asyncio.IncompleteReadError, json.JSONDecodeError,
                    UnicodeDecodeError, RuntimeError) as e:
                async with self._lock:
                    await self.close()
                if self._first_failure_ts is None:
                    self._first_failure_ts = time.monotonic()

                if delivery == DeliveryState.SENT and not self._is_retry_safe(cmd):
                    self._ledger.record(op_id, CommandStatus.FAILED)
                    raise ConnectionError(self._describe_failure(cmd)) from e

                if attempt >= self._max_retries:
                    self._ledger.record(op_id, CommandStatus.FAILED)
                    raise ConnectionError(self._describe_failure(cmd)) from e

                attempt += 1
                delay = min(
                    self._backoff_min_s * (2 ** attempt), self._backoff_max_s
                )
                await asyncio.sleep(delay + random.uniform(0, delay * 0.1))
                continue

            if result.get("id") != msg_id:
                async with self._lock:
                    await self.close()
                raise ConnectionError(
                    f"Response ID mismatch: expected {msg_id}, got {result.get('id')}"
                )

            delivery = DeliveryState.DELIVERED
            self._state = BridgeState.CONNECTED
            if self._first_failure_ts is not None:
                self._first_failure_ts = None
            return result

        raise RuntimeError(
            f"_send_with_retry exhausted {self._max_retries} retries for cmd={cmd!r}"
        )

    def _describe_failure(self, cmd: str) -> str:
        """Override in engine bridge to provide engine-specific error message."""
        return (
            f"Editor not responding. "
            f"Check port :{self._port} and ensure the MCP plugin is enabled."
        )

    def _reconnect_cooldown_ok(self) -> bool:
        return (time.monotonic() - self._last_reconnect_at) >= self._reconnect_backoff

    async def _read_response(self, timeout: float = 30.0) -> dict:
        payload = await frame_read_with_timeout(self._reader, timeout)
        data = json.loads(payload.decode("utf-8"))
        if not isinstance(data, dict):
            raise ConnectionError("expected JSON object")
        return data
