"""Port-file I/O primitives shared across engine MCPs.

Port files live in an engine-specific directory (e.g. ~/.godot-biome-mcp/ports/).
Format: line 0 = PID, line 1 = project path (optional).
Filename: <port>.port

Engines supply their own ports_dir(); this module provides the read/write/query
logic that is identical across Unity, Godot, and Unreal (P7: one fact, one place).
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

from biome_mcp.lockfile import is_pid_alive

_MAX_PORT_FILE_BYTES = 8 * 1024
_MAX_PORT_TEXT_BYTES = 64
_MAX_PROJECT_PATH_BYTES = 8192


def canonical_project_path(value: str | Path) -> str:
    """Return a comparison-safe project path without requiring it to exist."""
    return os.path.normcase(os.path.realpath(os.path.abspath(os.fspath(value))))


def read_port_file_lines(path: Path, max_lines: int = 3) -> list[str]:
    """Read a bounded head of a port file (defense against oversized inputs).

    Preserves empty lines in their original positions so downstream
    project_path extraction remains index-stable.
    """
    try:
        if path.stat().st_size > _MAX_PORT_FILE_BYTES:
            return []
        data = path.read_bytes()[:_MAX_PORT_FILE_BYTES]
    except OSError:
        return []
    if not data:
        return []
    raw_lines = data.split(b"\n")
    if max_lines > 0:
        raw_lines = raw_lines[:max_lines]
    out: list[str] = []
    for idx, raw_line in enumerate(raw_lines):
        if idx == 0 and len(raw_line) > _MAX_PORT_TEXT_BYTES:
            return []
        if idx > 0 and len(raw_line) > _MAX_PROJECT_PATH_BYTES:
            return []
        out.append(raw_line.decode("utf-8", errors="replace").rstrip("\r"))
    return out


def write_port_file(
    ports_dir: Path, port: int, project_path: str | None = None
) -> Path:
    """Write <port>.port with PID and optional project path."""
    ports_dir.mkdir(parents=True, exist_ok=True)
    p = ports_dir / f"{port}.port"
    lines = [str(os.getpid())]
    if project_path:
        lines.append(project_path)
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


def remove_port_file(ports_dir: Path, port: int) -> None:
    """Remove a port file."""
    (ports_dir / f"{port}.port").unlink(missing_ok=True)


def _iter_port_files(
    pattern: str, *dirs: Path
) -> Iterator[Path]:
    """Yield matching port files from one or more directories."""
    for d in dirs:
        if d.exists():
            yield from d.glob(pattern)


def read_pid_from_port_file(
    port: int,
    ports_dir: Path,
    project_path: str | Path | None = None,
    extra_dirs: tuple[Path, ...] = (),
) -> int | None:
    """Read PID from port files matching the given port.

    Skips dead PIDs. When project_path is supplied, only files with matching
    canonical project may identify the process.
    """
    expected = canonical_project_path(project_path) if project_path is not None else None
    candidates: list[tuple[float, int]] = []
    for f in _iter_port_files("*.port", ports_dir, *extra_dirs):
        try:
            if int(f.stem) != port:
                continue
            lines = read_port_file_lines(f, max_lines=2)
            if not lines:
                continue
            pid = int(lines[0])
            if expected is not None:
                if len(lines) < 2 or not lines[1].strip():
                    continue
                if canonical_project_path(lines[1].strip()) != expected:
                    continue
            if is_pid_alive(pid):
                candidates.append((f.stat().st_mtime, pid))
        except (ValueError, IndexError, OSError):
            continue
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][1]


def find_newest_port_for_project(
    ports_dir: Path,
    project_path: str | Path | None = None,
    cwd: Path | None = None,
    project_markers: list[str] | None = None,
) -> int | None:
    """Return the best available port for the given project.

    Priority:
    1. Longest-prefix project path match (most specific)
    2. CWD-detected project path match (if project_markers supplied)
    3. Newest mtime among alive entries (tiebreak: highest port)

    Dead-PID port files are unlinked as a side-effect.
    Returns None when no live port files exist.
    """
    if not ports_dir.exists():
        return None

    expected = canonical_project_path(project_path) if project_path is not None else None

    # Detect project from CWD if markers supplied and no explicit project_path
    if expected is None and cwd is not None and project_markers:
        for directory in [cwd, *cwd.parents]:
            for marker in project_markers:
                if "*" in marker:
                    if any(directory.glob(marker)):
                        expected = canonical_project_path(directory)
                        break
                elif (directory / marker).exists():
                    expected = canonical_project_path(directory)
                    break
            if expected:
                break

    alive: list[tuple[float, int, int]] = []  # (mtime, port, path_len)
    for f in ports_dir.glob("*.port"):
        try:
            port = int(f.stem)
            lines = read_port_file_lines(f, max_lines=2)
            if not lines:
                continue
            pid = int(lines[0])
        except (ValueError, IndexError):
            continue
        if not is_pid_alive(pid):
            with __import__("contextlib").suppress(OSError):
                f.unlink()
            continue
        try:
            mtime = f.stat().st_mtime
        except OSError:
            mtime = 0.0
        file_project = lines[1].strip() if len(lines) > 1 and lines[1].strip() else None
        path_len = 0
        if expected is not None and file_project:
            canon = canonical_project_path(file_project)
            if canon == expected or expected.startswith(canon + os.sep):
                path_len = len(canon)
        alive.append((mtime, port, path_len))

    if not alive:
        return None

    if expected is not None:
        project_matches = [(mtime, port, pl) for mtime, port, pl in alive if pl > 0]
        if project_matches:
            project_matches.sort(key=lambda t: (t[2], t[0], t[1]), reverse=True)
            return project_matches[0][1]

    # Newest mtime wins (tiebreak: highest port)
    alive.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return alive[0][1]


def read_port_for_pid(
    pid: int,
    ports_dir: Path,
    project_path: str | Path | None = None,
    extra_dirs: tuple[Path, ...] = (),
) -> int | None:
    """Read the current port for a given PID from port files.

    Mirror of read_pid_from_port_file's port->pid lookup.
    """
    if not is_pid_alive(pid):
        return None
    expected = canonical_project_path(project_path) if project_path is not None else None
    for f in _iter_port_files("*.port", ports_dir, *extra_dirs):
        try:
            lines = read_port_file_lines(f, max_lines=2)
            if not lines or int(lines[0]) != pid:
                continue
            port = int(f.stem)
        except (ValueError, IndexError, OSError):
            continue
        if expected is not None:
            if len(lines) < 2 or not lines[1].strip():
                continue
            if canonical_project_path(lines[1].strip()) != expected:
                continue
        return port
    return None
