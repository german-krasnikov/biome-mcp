"""Tests for find_newest_port_for_project() in transport/port_file.py."""
from __future__ import annotations

import os
from pathlib import Path

from biome_mcp.transport.port_file import find_newest_port_for_project


def test_find_newest_port_for_project_exact_match(tmp_path: Path) -> None:
    """Exact project path match returns that port, ignoring other projects."""
    d = tmp_path / "ports"
    d.mkdir()
    p_demo = d / "9500.port"
    p_demo.write_text(f"99999999\n{tmp_path / 'Demo'}\n", encoding="utf-8")
    p_test = d / "9547.port"
    p_test.write_text(f"{os.getpid()}\n{tmp_path / 'TEST'}\n", encoding="utf-8")

    result = find_newest_port_for_project(d, project_path=str(tmp_path / "TEST"))
    assert result == 9547


def test_find_newest_port_for_project_no_match_newest_mtime(tmp_path: Path) -> None:
    """No project match → newest alive port wins."""
    d = tmp_path / "ports"
    d.mkdir()
    cur_pid = os.getpid()
    p_old = d / "9500.port"
    p_old.write_text(f"{cur_pid}\n", encoding="utf-8")
    p_new = d / "9547.port"
    p_new.write_text(f"{cur_pid}\n", encoding="utf-8")
    os.utime(str(p_old), (1_000_000.0, 1_000_000.0))
    os.utime(str(p_new), (2_000_000.0, 2_000_000.0))

    result = find_newest_port_for_project(d)
    assert result == 9547


def test_find_newest_port_for_project_cleans_dead_pids(tmp_path: Path) -> None:
    """Dead-PID port files are removed as a side-effect."""
    d = tmp_path / "ports"
    d.mkdir()
    stale = d / "9500.port"
    stale.write_text("99999999\n", encoding="utf-8")

    result = find_newest_port_for_project(d)
    assert result is None
    assert not stale.exists()


def test_find_newest_port_for_project_empty_dir(tmp_path: Path) -> None:
    """Empty ports dir returns None."""
    d = tmp_path / "ports"
    d.mkdir()
    assert find_newest_port_for_project(d) is None


def test_find_newest_port_for_project_nonexistent_dir(tmp_path: Path) -> None:
    """Nonexistent dir returns None without raising."""
    d = tmp_path / "no_such_dir"
    assert find_newest_port_for_project(d) is None
