"""S13-S14: port file registry."""
from __future__ import annotations

import os
from pathlib import Path

from biome_mcp.cli.app_profile import AppProfile
from biome_mcp.cli.ports import iter_port_files, remove_port_file, write_port_file


def _profile(tmp_path: Path) -> AppProfile:
    return AppProfile(app_name="test-app", data_dir=tmp_path)


def test_s13_write_port_file(tmp_path: Path) -> None:
    profile = _profile(tmp_path)
    p = write_port_file(6400, 12345, profile)
    assert p.exists()
    assert p.name == "6400.port"
    assert p.read_text(encoding="utf-8") == "12345"


def test_s13_remove_port_file(tmp_path: Path) -> None:
    profile = _profile(tmp_path)
    write_port_file(6400, 12345, profile)
    remove_port_file(6400, profile)
    assert not (tmp_path / "ports" / "6400.port").exists()


def test_s14_iter_port_files(tmp_path: Path, monkeypatch: object) -> None:
    profile = _profile(tmp_path)
    write_port_file(6400, 100, profile)
    write_port_file(6401, 200, profile)
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]

    result = sorted(iter_port_files(profile))  # sort by port for determinism
    assert [(r[0], r[1], r[2]) for r in result] == [(6400, 100, None), (6401, 200, None)]
    assert all(isinstance(r[3], float) for r in result)


def test_s14_iter_empty(tmp_path: Path) -> None:
    profile = _profile(tmp_path)
    assert list(iter_port_files(profile)) == []


def test_s14_iter_bad_pid(tmp_path: Path) -> None:
    """Unparseable PID (None) entries are still yielded — no alive check possible."""
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    (d / "6400.port").write_text("not_a_pid", encoding="utf-8")
    result = list(iter_port_files(profile))
    assert len(result) == 1
    assert result[0][:3] == (6400, None, None)


def test_s14_iter_ignores_non_numeric_stem(tmp_path: Path) -> None:
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    (d / "foo.port").write_text("123", encoding="utf-8")
    assert list(iter_port_files(profile)) == []


def test_s14_iter_includes_project_path(tmp_path: Path, monkeypatch: object) -> None:
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    (d / "6400.port").write_text("100\n/my/project\n", encoding="utf-8")
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    result = list(iter_port_files(profile))
    assert len(result) == 1
    assert result[0][:3] == (6400, 100, "/my/project")


def test_s14_iter_blank_project_path_is_none(tmp_path: Path, monkeypatch: object) -> None:
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    (d / "6400.port").write_text("100\n\n", encoding="utf-8")
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    result = list(iter_port_files(profile))
    assert len(result) == 1
    assert result[0][:3] == (6400, 100, None)


# ---------------------------------------------------------------------------
# New behavior: 4-tuples with mtime, passive stale cleanup
# ---------------------------------------------------------------------------

def test_iter_port_files_yields_four_tuples(tmp_path: Path) -> None:
    """iter_port_files yields (port, pid, path, mtime) 4-tuples."""
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    pf = d / "6400.port"
    pf.write_text("99999999\n/some/project\n", encoding="utf-8")
    # PID 99999999 is definitely dead — but pid=None entries should still yield
    # We just need a parseable entry; use current pid so it's alive
    pf.write_text(f"{os.getpid()}\n/some/project\n", encoding="utf-8")

    result = list(iter_port_files(profile))
    assert len(result) == 1
    port_val, pid, path, mtime = result[0]
    assert port_val == 6400
    assert pid == os.getpid()
    assert path == "/some/project"
    assert isinstance(mtime, float)


def test_iter_port_files_cleans_dead_pids(tmp_path: Path) -> None:
    """Dead-PID port files are unlinked and not yielded."""
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    pf = d / "9500.port"
    pf.write_text("99999999\n", encoding="utf-8")  # PID way above macOS max

    result = list(iter_port_files(profile))
    assert result == []
    assert not pf.exists()  # passive cleanup deleted the stale file
