"""Measure Codex usage per verified task on disposable native libGDX worlds."""

import argparse
import asyncio
import json
import os
import platform
import shutil
import signal
import sys
import time
from contextlib import redirect_stdout, suppress
from importlib.metadata import version
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from tests.model_task_scoring import score_trace, summarize

TASKS = {
    "read": (
        "Read the live 3D hierarchy. Return the stable IDs of all immediate "
        'children of the object named Tower as JSON {"ids":["..."]}.'
    ),
    "edit": (
        'In the live 3D world, rename the object named "{source}" to "Pilot Light". '
        "Verify the live object in a separate read after the rename, then return JSON "
        '{{"id":"...", "name":"..."}}.'
    ),
}
PREFIX = (
    "Use only the engine MCP tools to complete this task. The engine is running. "
    "Use world hierarchy or object inspection tools to read. Do not execute batches. "
    "Return only the requested JSON in your final answer. "
)


def host_failure(code, stdout, stderr):
    """Classify failed host attempts without publishing raw diagnostics."""
    if code == 0:
        return None
    if code == -1:
        return "host_timeout"
    if code < 0:
        try:
            return signal.Signals(-code).name
        except ValueError:
            return "host_signal"
    diagnostic = (stdout + b"\n" + stderr).decode(errors="replace").lower()
    if "startup timed out" in diagnostic or "mcp startup timeout" in diagnostic:
        return "mcp_startup_timeout"
    if "rate limit" in diagnostic or "429 too many requests" in diagnostic:
        return "rate_limited"
    if "mcp startup failed" in diagnostic or "failed to initialize mcp" in diagnostic:
        return "mcp_startup_failed"
    if "stream disconnected" in diagnostic or "error sending request" in diagnostic:
        return "host_connection_failed"
    return "host_failed"


async def run_host(args, profile, prompt, client_dir, project):
    return await run_stdio_host(
        args,
        PREFIX + prompt,
        client_dir,
        ["serve", "--profile", profile],
        {"LIBGDX_MCP_PROJECT_PATH": str(project)},
    )


async def run_stdio_host(args, prompt, client_dir, server_args, env):
    if any(not key.isascii() or not key.isidentifier() for key in env):
        raise ValueError("MCP environment names must be ASCII identifiers")
    answer_path = client_dir / "answer.json"
    setting = {
        f"projects.{json.dumps(str(client_dir))}.trust_level": "trusted",
        "model_reasoning_effort": "low",
        "mcp_servers.engine.command": str(args.cli),
        "mcp_servers.engine.args": server_args,
        **{f"mcp_servers.engine.env.{key}": value for key, value in env.items()},
        "mcp_servers.engine.required": True,
        "mcp_servers.engine.startup_timeout_sec": 60,
        "mcp_servers.engine.default_tools_approval_mode": "approve",
    }
    # The disposable trusted working directory has no user or project instructions.
    command = [
        args.host,
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "-s",
        "read-only",
        "-C",
        str(client_dir),
        "-m",
        args.model,
        "--json",
        "--output-last-message",
        str(answer_path),
    ]
    for key, value in setting.items():
        command.extend(["-c", f"{key}={json.dumps(value)}"])
    command.append(prompt)
    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    output = asyncio.create_task(proc.stdout.read())
    diagnostics = asyncio.create_task(proc.stderr.read())
    try:
        async with asyncio.timeout(args.timeout):
            await proc.wait()
        code = proc.returncode
    except (TimeoutError, asyncio.CancelledError):
        with suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        await proc.wait()
        if asyncio.current_task().cancelling():
            raise
        code = -1
    answer = answer_path.read_text() if answer_path.exists() else ""
    stdout = await output
    failure = host_failure(code, stdout, await diagnostics)
    return stdout.decode(errors="replace").splitlines(), answer, code, failure


async def seed_fixture(bridge, project, ident, source_name):
    path = "assets/kpi.scene3d.json"
    document = {
        "format": "biome.scene3d",
        "version": 1,
        "objects": [
            {
                "id": ident,
                "name": source_name,
                "primitive": "group",
                "size": [1, 1, 1],
                "parent_id": "tower",
                "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
                "color": None,
            }
        ],
    }
    (project / path).write_text(json.dumps(document))
    await bridge.send("open_world_scene", {"path": path})
    rows = (await bridge.send("get_world_tree", {}))["objects"]
    assert any(r["id"] == ident and r["name"] == source_name for r in rows), rows
    return {"ids": [r["id"] for r in rows if r.get("parent_id") == "tower"]}


async def run(args):
    sys.path.insert(0, str(args.repo / "tests"))
    from run_3d import world_desktop
    from run_live import IDENTITY

    print(
        json.dumps(
            {
                "host": (await host_version(args.host)),
                "model": args.model,
                "reasoning_effort": "low",
                "cache": "host-managed",
                "mcp_startup_timeout_seconds": 60,
                "platform": platform.platform(),
                "engine_build": IDENTITY.read_text().strip(),
                "framework": version("biome-mcp"),
                "fastmcp": version("fastmcp"),
                "adapter": version("biome-libgdx-mcp"),
            }
        ),
        flush=True,
    )
    records = []
    for repeat in range(args.repeats):
        for index, task in enumerate(TASKS):
            profiles = ("full", "compact") if (repeat + index) % 2 == 0 else ("compact", "full")
            variant = token_hex(8)
            ident = f"beacon-{variant}"
            source_name = f"Beacon {variant[:6]}"
            prompt = TASKS[task] if task == "read" else TASKS[task].format(source=source_name)
            for profile in profiles:
                expected = {"id": ident, "name": "Pilot Light"} if task == "edit" else {"ids": []}
                lines, answer, code, failure = [], "", -1, None
                oracle = False
                error = None
                started = time.monotonic()
                with TemporaryDirectory() as scene, TemporaryDirectory() as work:
                    project = Path(scene).resolve()
                    try:
                        with redirect_stdout(sys.stderr):
                            async with world_desktop(project) as bridge:
                                seed = await seed_fixture(bridge, project, ident, source_name)
                                if task == "read":
                                    expected = seed
                                await bridge.disconnect()
                                started = time.monotonic()
                                lines, answer, code, failure = await run_host(
                                    args, profile, prompt, Path(work).resolve(), project
                                )
                                after = (await bridge.send("get_world_tree", {}))["objects"]
                            if task == "edit":
                                oracle = any(
                                    r["id"] == ident and r["name"] == expected["name"]
                                    for r in after
                                )
                            else:
                                oracle = {
                                    r["id"] for r in after if r.get("parent_id") == "tower"
                                } == set(expected["ids"])
                    except Exception as exc:
                        error = type(exc).__name__
                    elapsed = time.monotonic() - started
                    row = score_trace(lines, answer, expected, task, code)
                    row["success"] &= oracle
                    row.update(
                        profile=profile,
                        task=task,
                        repeat=repeat,
                        fixture=variant,
                        oracle=oracle,
                        fixture_error=error,
                        host_error=failure,
                        seconds=round(elapsed, 2),
                    )
                    print(json.dumps(row), flush=True)
                    records.append(row)
    for profile in ("full", "compact"):
        print(json.dumps({profile: summarize([r for r in records if r["profile"] == profile])}))
    return all(r["success"] and r["usage"] is not None for r in records)


async def host_version(host):
    proc = await asyncio.create_subprocess_exec(host, "--version", stdout=asyncio.subprocess.PIPE)
    stdout, _ = await proc.communicate()
    return stdout.decode().strip()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo", type=Path, default=Path(__file__).resolve().parents[2] / "biome-libgdx-mcp"
    )
    parser.add_argument("--cli", type=Path, required=True, help="Installed libgdx-mcp launcher")
    parser.add_argument("--host", default=shutil.which("codex") or "codex")
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=180)
    opts = parser.parse_args()
    if opts.repeats < 1 or opts.timeout < 1:
        parser.error("--repeats and --timeout must be positive")
    opts.cli = opts.cli.resolve(strict=True)
    sys.exit(0 if asyncio.run(run(opts)) else 1)
