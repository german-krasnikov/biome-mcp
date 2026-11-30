"""S8-S12: ConnectionResolver priority chain."""
from __future__ import annotations

import json
from pathlib import Path

from biome_mcp.cli.app_profile import AppProfile
from biome_mcp.cli.ports import write_port_file
from biome_mcp.cli.resolver import ConnectionResolver


def _profile(tmp_path: Path) -> AppProfile:
    return AppProfile(
        app_name="test-app",
        protocol="tcp",
        default_port=6400,
        default_host="localhost",
        data_dir=tmp_path,
    )


def test_s8_cli_flag_highest_priority(tmp_path: Path) -> None:
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve(cli_port=6401)
    assert spec.port == 6401
    assert spec.source == "flag"
    assert spec.host == "localhost"


def test_s8_cli_flag_with_host(tmp_path: Path) -> None:
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve(cli_port=6401, cli_host="10.0.0.1")
    assert spec.host == "10.0.0.1"
    assert spec.source == "flag"


def test_s9_env_var(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("BIOME_TEST_APP_PORT", "7000")  # type: ignore[attr-defined]
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve()
    assert spec.port == 7000
    assert spec.source == "env"


def test_s9_env_var_with_host(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("BIOME_TEST_APP_PORT", "7000")  # type: ignore[attr-defined]
    monkeypatch.setenv("BIOME_TEST_APP_HOST", "10.0.0.2")  # type: ignore[attr-defined]
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve()
    assert spec.host == "10.0.0.2"


def test_s10_config_file(tmp_path: Path) -> None:
    cfg_path = tmp_path / "cli-config.json"
    cfg_path.write_text(json.dumps({"host": "10.0.0.3", "port": 8000}), encoding="utf-8")
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve()
    assert spec.port == 8000
    assert spec.host == "10.0.0.3"
    assert spec.source == "config"


def test_s11_port_file(tmp_path: Path, monkeypatch: object) -> None:
    profile = _profile(tmp_path)
    write_port_file(9000, 99999, profile)
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "biome_mcp.cli.ports.is_pid_alive", lambda pid: True,
    )
    r = ConnectionResolver(profile)
    spec = r.resolve()
    assert spec.port == 9000
    assert spec.source == "port_file"


def test_s11_port_file_stale_skipped(tmp_path: Path, monkeypatch: object) -> None:
    profile = _profile(tmp_path)
    write_port_file(9000, 99999, profile)
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "biome_mcp.cli.ports.is_pid_alive", lambda pid: False,
    )
    r = ConnectionResolver(profile)
    spec = r.resolve()
    assert spec.source == "default"


def test_s12_default_fallback(tmp_path: Path) -> None:
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve()
    assert spec.port == 6400
    assert spec.host == "localhost"
    assert spec.source == "default"
    assert spec.protocol == "tcp"
    assert spec.app_name == "test-app"


def test_s11_lockfile_fallback(tmp_path: Path, monkeypatch: object) -> None:
    """Lockfile-only server (no port file) is found by resolve()."""
    profile = _profile(tmp_path)
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir()
    (lock_dir / "server-6500-111.lock").write_text("111", encoding="utf-8")

    monkeypatch.setattr(  # type: ignore[attr-defined]
        "biome_mcp.cli.resolver.list_servers",
        lambda d: [{"port": 6500, "pid": 111, "lock_path": lock_dir / "server-6500-111.lock"}],
    )
    r = ConnectionResolver(profile)
    spec = r.resolve()
    assert spec.port == 6500
    assert spec.source == "lock"


def test_s8_flag_beats_env(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("BIOME_TEST_APP_PORT", "7000")  # type: ignore[attr-defined]
    r = ConnectionResolver(_profile(tmp_path))
    spec = r.resolve(cli_port=6401)
    assert spec.source == "flag"
    assert spec.port == 6401


def test_alias_env_var_in_resolver(tmp_path: Path, monkeypatch: object) -> None:
    """Profile.env_aliases passed through to env_port/env_host."""
    profile = AppProfile(
        app_name="test-app",
        default_port=6400,
        data_dir=tmp_path,
        env_aliases=(("LEGACY_PORT", "PORT"),),
    )
    monkeypatch.setenv("LEGACY_PORT", "7777")  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve()
    assert spec.port == 7777
    assert spec.source == "env"


# ---------------------------------------------------------------------------
# project_path matching
# ---------------------------------------------------------------------------

def _write_port_with_path(profile: AppProfile, port: int, pid: int, project_path: str) -> None:
    d = profile.data_dir / "ports"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{port}.port").write_text(f"{pid}\n{project_path}\n", encoding="utf-8")


def test_project_path_prefers_matching_port_file(tmp_path: Path, monkeypatch: object) -> None:
    """project_path match wins over alphabetical-first port file."""
    profile = _profile(tmp_path)
    _write_port_with_path(profile, 9000, 100, str(tmp_path / "ProjectA"))
    _write_port_with_path(profile, 9001, 200, str(tmp_path / "ProjectB"))
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve(project_path=str(tmp_path / "ProjectB" / "Assets"))
    assert spec.port == 9001
    assert spec.source == "port_file"


def test_project_path_no_match_falls_back_to_newest_mtime(
    tmp_path: Path, monkeypatch: object,
) -> None:
    """No project_path match → newest mtime port file wins."""
    import os as _os
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    p9000 = d / "9000.port"
    p9000.write_text(f"100\n{tmp_path / 'ProjectA'}\n", encoding="utf-8")
    p9001 = d / "9001.port"
    p9001.write_text(f"200\n{tmp_path / 'ProjectB'}\n", encoding="utf-8")
    # 9001 is newer → should win
    _os.utime(str(p9000), (1_000_000.0, 1_000_000.0))
    _os.utime(str(p9001), (2_000_000.0, 2_000_000.0))
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve(project_path=str(tmp_path / "Unrelated"))
    assert spec.port == 9001  # newest mtime wins


def test_project_path_exact_match(tmp_path: Path, monkeypatch: object) -> None:
    """Exact project root (not subdir) also matches."""
    profile = _profile(tmp_path)
    _write_port_with_path(profile, 9000, 100, str(tmp_path / "ProjectA"))
    _write_port_with_path(profile, 9001, 200, str(tmp_path / "ProjectB"))
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve(project_path=str(tmp_path / "ProjectA"))
    assert spec.port == 9000


def test_project_path_longest_prefix_wins(tmp_path: Path, monkeypatch: object) -> None:
    """Two overlapping project paths → longer (more specific) prefix wins."""
    profile = _profile(tmp_path)
    root = str(tmp_path / "Workspace")
    sub = str(tmp_path / "Workspace" / "SubProject")
    _write_port_with_path(profile, 9000, 100, root)
    _write_port_with_path(profile, 9001, 200, sub)
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve(project_path=sub + "/Assets")
    assert spec.port == 9001  # sub-project (longer path) wins


def test_project_path_none_falls_back_to_newest_mtime(tmp_path: Path, monkeypatch: object) -> None:
    """project_path=None with no CWD match → newest mtime wins."""
    import os as _os
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    p9000 = d / "9000.port"
    p9000.write_text(f"100\n{tmp_path / 'ProjectA'}\n", encoding="utf-8")
    p9001 = d / "9001.port"
    p9001.write_text(f"200\n{tmp_path / 'ProjectB'}\n", encoding="utf-8")
    _os.utime(str(p9000), (1_000_000.0, 1_000_000.0))
    _os.utime(str(p9001), (2_000_000.0, 2_000_000.0))
    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    monkeypatch.setattr("biome_mcp.cli.resolver._detect_project_from_cwd", lambda p: None)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve()
    assert spec.port == 9001  # newest mtime, not alphabetically first


# ---------------------------------------------------------------------------
# New behavior: mtime-based fallback + CWD detection
# ---------------------------------------------------------------------------

def test_resolve_port_file_no_project_newest_mtime_wins(
    tmp_path: Path, monkeypatch: object,
) -> None:
    """With no project path, newest mtime port wins, not smallest port number."""
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    # 9500 is older (smaller port number, would win under old behavior)
    p9500 = d / "9500.port"
    p9500.write_text("100\n", encoding="utf-8")
    # 9547 is newer
    p9547 = d / "9547.port"
    p9547.write_text("200\n", encoding="utf-8")
    # Set explicit mtimes: 9500 older, 9547 newer
    old_time = 1_000_000.0
    new_time = 2_000_000.0
    import os as _os
    _os.utime(str(p9500), (old_time, old_time))
    _os.utime(str(p9547), (new_time, new_time))

    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    monkeypatch.setattr("biome_mcp.cli.resolver._detect_project_from_cwd", lambda p: None)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve()
    assert spec.port == 9547  # newest mtime wins, not 9500 (alphabetically first)
    assert spec.source == "port_file"


def test_resolve_port_file_cwd_project_match(
    tmp_path: Path, monkeypatch: object,
) -> None:
    """CWD matching auto-detects the right project port when no --port given."""
    test_project = tmp_path / "TEST"
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    (d / "9500.port").write_text(f"100\n{tmp_path / 'Demo'}\n", encoding="utf-8")
    (d / "9547.port").write_text(f"200\n{test_project}\n", encoding="utf-8")

    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "biome_mcp.cli.resolver._detect_project_from_cwd",
        lambda p: str(test_project),
    )
    spec = ConnectionResolver(profile).resolve()
    assert spec.port == 9547  # matched CWD project


def test_resolve_port_file_project_over_mtime(
    tmp_path: Path, monkeypatch: object,
) -> None:
    """Project path match wins even if that port file has older mtime."""
    import os as _os
    profile = _profile(tmp_path)
    d = tmp_path / "ports"
    d.mkdir()
    # Demo: newer mtime (would win on mtime)
    p_demo = d / "9500.port"
    p_demo.write_text(f"100\n{tmp_path / 'Demo'}\n", encoding="utf-8")
    _os.utime(str(p_demo), (2_000_000.0, 2_000_000.0))
    # TEST: older mtime (but matches project_path)
    p_test = d / "9547.port"
    p_test.write_text(f"200\n{tmp_path / 'TEST'}\n", encoding="utf-8")
    _os.utime(str(p_test), (1_000_000.0, 1_000_000.0))

    monkeypatch.setattr("biome_mcp.cli.ports.is_pid_alive", lambda pid: True)  # type: ignore[attr-defined]
    spec = ConnectionResolver(profile).resolve(
        project_path=str(tmp_path / "TEST"),
    )
    assert spec.port == 9547  # project match > mtime
