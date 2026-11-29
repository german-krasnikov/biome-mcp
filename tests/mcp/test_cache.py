"""CacheHint type validation."""

from biome_mcp.mcp.cache import CacheHint


def test_cache_hint_full():
    h: CacheHint = {"ttl_ms": 5000, "cache_scope": "global"}
    assert h["ttl_ms"] == 5000
    assert h["cache_scope"] == "global"


def test_cache_hint_partial():
    h: CacheHint = {"ttl_ms": 1000}
    assert "cache_scope" not in h


def test_cache_hint_empty():
    h: CacheHint = {}
    assert len(h) == 0
