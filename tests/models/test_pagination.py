"""PageSpec / PageResult pagination tests — Feature 5."""

from __future__ import annotations

import pytest

from biome_mcp.models.pagination import PageResult, PageSpec


# S1: defaults
def test_page_spec_defaults():
    ps = PageSpec()
    assert ps.limit == 50
    assert ps.cursor is None
    assert ps.offset() == 0


# S2: encode/decode roundtrip
def test_page_spec_encode_decode():
    encoded = PageSpec.encode(10)
    assert isinstance(encoded, str)
    assert len(encoded) > 0
    ps = PageSpec(cursor=encoded)
    assert ps.offset() == 10


# S3: limit=0 raises ValueError
def test_page_spec_zero_limit_raises():
    with pytest.raises(ValueError):
        PageSpec(limit=0)


# S4: from_slice first page
def test_page_result_from_slice_has_more():
    items = list(range(10))
    pr = PageResult.from_slice(items, offset=0, limit=5, total=10)
    assert pr.has_more is True
    assert len(pr.items) == 5
    assert pr.next_cursor is not None
    assert pr.total == 10


# S5: from_slice last page
def test_page_result_from_slice_last_page():
    items = list(range(10))
    pr = PageResult.from_slice(items, offset=5, limit=5, total=10)
    assert pr.has_more is False
    assert pr.next_cursor is None
    assert len(pr.items) == 5


# S6: items stored as tuple
def test_page_result_items_are_tuple():
    pr = PageResult.from_slice(["a", "b"], offset=0, limit=5, total=2)
    assert isinstance(pr.items, tuple)


# bonus: malformed cursor raises ValueError
def test_page_spec_invalid_cursor_raises():
    with pytest.raises(ValueError, match="invalid cursor"):
        PageSpec(cursor="!!!notbase64###").offset()
