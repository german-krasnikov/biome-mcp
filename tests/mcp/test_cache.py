"""CacheHint and ETagStore tests."""

from biome_mcp.mcp.cache import CacheHint, ETagStore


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


# --- ETagStore ---


def test_etag_store_compute_deterministic():
    store = ETagStore()
    e1 = store.compute("tool", "{}", "result text")
    e2 = store.compute("tool", "{}", "result text")
    assert e1 == e2
    assert len(e1) == 16


def test_etag_store_different_inputs():
    store = ETagStore()
    e1 = store.compute("tool_a", "{}", "text")
    e2 = store.compute("tool_b", "{}", "text")
    assert e1 != e2


def test_etag_store_get_returns_none_for_unknown():
    store = ETagStore()
    assert store.get("unknown", "{}") is None


def test_etag_store_get_after_compute():
    store = ETagStore()
    etag = store.compute("tool", '{"x":1}', "result")
    assert store.get("tool", '{"x":1}') == etag


def test_etag_store_maxsize_eviction():
    store = ETagStore(maxsize=2)
    store.compute("a", "{}", "1")
    store.compute("b", "{}", "2")
    store.compute("c", "{}", "3")
    assert store.get("a", "{}") is None
    assert store.get("b", "{}") is not None
    assert store.get("c", "{}") is not None
