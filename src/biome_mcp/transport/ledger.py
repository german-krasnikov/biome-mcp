"""Command ledger — tracks per-op_id delivery/command lifecycle."""
import enum
import time
from dataclasses import dataclass


class DeliveryState(enum.Enum):
    UNSENT = "unsent"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"


class CommandStatus(enum.Enum):
    NOT_FOUND = "not_found"
    SENT = "sent"
    ACCEPTED = "accepted"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class _LedgerEntry:
    status: CommandStatus
    result: dict | None = None
    ts: float | None = None

    def __post_init__(self):
        if self.ts is None:
            self.ts = time.monotonic()


_STATUS_ORDER = {
    CommandStatus.NOT_FOUND: 0,
    CommandStatus.SENT: 1,
    CommandStatus.ACCEPTED: 2,
    CommandStatus.COMPLETED: 3,
    CommandStatus.FAILED: 3,
}


class CommandLedger:
    TTL = 300.0

    def __init__(self) -> None:
        self._store: dict[str, _LedgerEntry] = {}

    def record(self, op_id: str, status: CommandStatus, result: dict | None = None) -> None:
        if not op_id:
            return
        existing = self._store.get(op_id)
        if existing and _STATUS_ORDER.get(status, 0) < _STATUS_ORDER.get(existing.status, 0):
            return
        self._store[op_id] = _LedgerEntry(
            status=status,
            result=result if result is not None else (existing.result if existing else None),
            ts=existing.ts if existing else time.monotonic(),
        )
        self._evict()

    def get(self, op_id: str) -> tuple[CommandStatus, dict | None]:
        entry = self._store.get(op_id)
        if entry is None:
            return CommandStatus.NOT_FOUND, None
        if time.monotonic() - entry.ts > self.TTL:
            del self._store[op_id]
            return CommandStatus.NOT_FOUND, None
        return entry.status, entry.result

    def _evict(self) -> None:
        cutoff = time.monotonic() - self.TTL
        stale = [k for k, v in self._store.items() if v.ts < cutoff]
        for k in stale:
            del self._store[k]
