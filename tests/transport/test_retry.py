"""Tests for RetryPolicy dataclass."""
from __future__ import annotations

from biome_mcp.transport.retry import RetryPolicy


def test_retry_policy_defaults():
    p = RetryPolicy()
    assert p.max_retries == 3
    assert p.backoff_min_s == 0.5
    assert p.backoff_max_s == 30.0
    assert p.session_timeout == 300.0


def test_retry_policy_custom_values():
    p = RetryPolicy(max_retries=5, backoff_min_s=1.0, backoff_max_s=60.0, session_timeout=120.0)
    assert p.max_retries == 5
    assert p.backoff_min_s == 1.0
    assert p.backoff_max_s == 60.0
    assert p.session_timeout == 120.0


def test_retry_policy_is_dataclass():
    p1 = RetryPolicy()
    p2 = RetryPolicy()
    assert p1 == p2


def test_retry_policy_inequality():
    p1 = RetryPolicy(max_retries=3)
    p2 = RetryPolicy(max_retries=5)
    assert p1 != p2
