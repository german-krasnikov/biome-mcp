"""Tests for CommandLedger — shared transport ledger."""
from __future__ import annotations

import time
from unittest.mock import patch

import pytest

from biome_mcp.transport.ledger import CommandLedger, CommandStatus, DeliveryState


def test_record_and_get_returns_status():
    ledger = CommandLedger()
    ledger.record("op1", CommandStatus.SENT)
    status, result = ledger.get("op1")
    assert status == CommandStatus.SENT
    assert result is None


def test_state_progression_forward_only():
    ledger = CommandLedger()
    ledger.record("op1", CommandStatus.SENT)
    ledger.record("op1", CommandStatus.COMPLETED, {"ok": True})
    # Cannot go back from COMPLETED to SENT
    ledger.record("op1", CommandStatus.SENT)
    status, result = ledger.get("op1")
    assert status == CommandStatus.COMPLETED
    assert result == {"ok": True}


def test_unknown_op_returns_not_found():
    ledger = CommandLedger()
    status, result = ledger.get("nonexistent")
    assert status == CommandStatus.NOT_FOUND
    assert result is None


def test_expired_entry_returns_not_found():
    ledger = CommandLedger()
    with patch("time.monotonic", return_value=1000.0):
        ledger.record("op1", CommandStatus.SENT)
    with patch("time.monotonic", return_value=1000.0 + CommandLedger.TTL + 1):
        status, _ = ledger.get("op1")
    assert status == CommandStatus.NOT_FOUND


def test_delivery_state_enum_values():
    assert DeliveryState.UNSENT.value == "unsent"
    assert DeliveryState.SENT.value == "sent"
    assert DeliveryState.DELIVERED.value == "delivered"
    assert DeliveryState.FAILED.value == "failed"


def test_command_status_enum_values():
    assert CommandStatus.NOT_FOUND.value == "not_found"
    assert CommandStatus.SENT.value == "sent"
    assert CommandStatus.COMPLETED.value == "completed"
    assert CommandStatus.FAILED.value == "failed"


def test_result_preserved_on_redundant_record():
    ledger = CommandLedger()
    ledger.record("op1", CommandStatus.SENT)
    ledger.record("op1", CommandStatus.ACCEPTED, {"data": 42})
    # Recording ACCEPTED again (same level) overwrites result
    ledger.record("op1", CommandStatus.COMPLETED, {"data": 99})
    _, result = ledger.get("op1")
    assert result == {"data": 99}
