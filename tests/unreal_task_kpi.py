"""Measure model usage on two verified tasks in a disposable native Unreal Editor.

Run as a module with the installed Unreal server Python; supply an UnrealEditor
executable and a matching built BiomeMCP plugin directory.
"""

import argparse
import asyncio
import json
import secrets
import shutil
import socket
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from unreal_mcp.bridge import UnrealBridge

from biome_mcp.errors import BiomeError
from tests.ecosystem_task_kpi import evidence
from tests.model_task_efficiency import run_stdio_host


async def wire(port, tool, **arguments):
    bridge = UnrealBridge(port=port)
    try:
        await bridge.connect()
        return await bridge.send(tool, arguments)
    finally:
        await bridge.close()


def make_project(root, plugin, port):
    name = "BiomeKpi" + secrets.token_hex(4)
    project = root / (name + ".uproject")
    project.write_text(
        json.dumps({"FileVersion": 3, "Plugins": [{"Name": "BiomeMCP", "Enabled": True}]})
    )
    (root / "Config").mkdir()
    (root / "Content").mkdir()
    (root / "Config/DefaultBiomeMCP.ini").write_text(
        f"[/Script/BiomeMCP.BiomeMCPSettings]\nPort={port}\n"
    )
    dst = root / "Plugins/BiomeMCP"
    dst.mkdir(parents=True)
    shutil.copy(plugin / "BiomeMCP.uplugin", dst)
    for folder in ("Source", "Binaries"):
        shutil.copytree(plugin / folder, dst / folder)
    return project


async def measure(args, port, role, source, target, actor_class, project_name):
    if role == "read":
        prompt = f"Read the actor labelled {source}. Return its engine class as the entire answer."
        label = source
        expected = actor_class
    else:
        prompt = (
            f"Rename the actor labelled {source} to {target}. Independently read the renamed "
            "actor through an MCP tool. Return its confirmed new label as the entire answer."
        )
        label = expected = target
    with TemporaryDirectory() as work:
        start = time.monotonic()
        lines, answer, code, failure = await run_stdio_host(
            args,
            f"Use engine MCP only. Verify get_version reports project:{project_name} first. "
            "If the project differs, stop. " + prompt,
            Path(work).resolve(),
            ["serve"],
            {"UNREAL_MCP_PORT": str(port)},
        )
        model_seconds = time.monotonic() - start

    def classify(tool, arguments, _result):
        if tool == "get_version" and any(
            f"project:{project_name}" in block.get("text", "")
            for block in _result.get("content", [])
        ):
            return "identity"
        if tool == "rename_actor" and arguments == {"label": source, "new_label": target}:
            return "edit"
        if tool in {"get_actor", "describe_actor"} and arguments.get("label") == label:
            return "read"

    usage, actions, calls, errors, pending, other, retries = evidence(lines, classify)
    if args.diagnostics:
        for line in lines:
            event = json.loads(line)
            item = event.get("item", {})
            if event["type"] == "item.completed" and item.get("type") == "mcp_tool_call":
                print("diagnostic", item["tool"], str(item.get("result"))[:340], file=sys.stderr)
        print("answer", repr(answer)[:240], file=sys.stderr)
    checked = await wire(port, "get_actor", label=label)
    confirmed = checked["ok"] and f"Label:{label} Class:{actor_class}" in checked["data"]
    if role == "edit":
        confirmed = confirmed and not (await wire(port, "get_actor", label=source))["ok"]
    proof = [kind for kind, _ in actions]
    ordered = (
        "read" in proof
        if role == "read"
        else "edit" in proof and "read" in proof[proof.index("edit") + 1 :]
    )
    success = bool(
        code == 0
        and not pending
        and not other
        and ordered
        and proof[:1] == ["identity"]
        and confirmed
        and answer.strip() == expected
    )
    print(
        json.dumps(
            {
                "engine": "Unreal",
                "task": role,
                "success": success,
                "oracle": confirmed,
                "verified_calls": proof,
                "calls": calls,
                "tool_errors": errors,
                "retries": retries,
                "model_seconds": round(model_seconds, 2),
                "seconds_with_oracle": round(time.monotonic() - start, 2),
                "usage": usage,
                "failure": failure,
            }
        ),
        flush=True,
    )
    return success


async def main(args):
    with TemporaryDirectory(prefix="biome-ue-kpi-") as directory:
        root = Path(directory).resolve()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        project = make_project(root, args.plugin, port)
        with (root / "editor-output.log").open("wb") as stream:
            command = [
                str(args.editor),
                str(project),
                "/Engine/Maps/Entry",
                "-unattended",
                "-NoSound",
                "-nosplash",
                "-NullRHI",
                "-NoLiveCoding",
                "-NoSourceControl",
                "-nop4",
            ]
            if args.arm64:
                command = ["arch", "-arm64", *command]
            editor = await asyncio.create_subprocess_exec(*command, stdout=stream, stderr=stream)
        try:
            async with asyncio.timeout(180):
                while editor.returncode is None:
                    try:
                        response = await wire(port, "get_version")
                    except (OSError, BiomeError):
                        await asyncio.sleep(0.5)
                        continue
                    assert response["ok"] and f"project:{project.stem}" in response["data"], (
                        response
                    )
                    break
                else:
                    raise RuntimeError(f"Disposable editor exited {editor.returncode}")
            source, target = ("Marker" + secrets.token_hex(4) for _ in range(2))
            actor_class = secrets.choice(("TargetPoint", "PointLight"))
            created = await wire(port, "create_actor", class_name=actor_class, label=source)
            assert created["ok"] and created["data"] == source, created
            read = await measure(args, port, "read", source, target, actor_class, project.stem)
            edited = read and await measure(
                args, port, "edit", source, target, actor_class, project.stem
            )
            if edited:
                assert (await wire(port, "rename_actor", label=target, new_label=source))["ok"]
                assert (await wire(port, "get_actor", label=source))["ok"]
                assert not (await wire(port, "get_actor", label=target))["ok"]
            return read and edited
        finally:
            if editor.returncode is None:
                editor.terminate()
                try:
                    await asyncio.wait_for(editor.wait(), 15)
                except TimeoutError:
                    editor.kill()
                    await editor.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for param in ("editor", "plugin", "cli", "host"):
        parser.add_argument("--" + param, type=Path, required=True)
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--arm64", action="store_true")
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--timeout", type=float, default=180)
    raise SystemExit(0 if asyncio.run(main(parser.parse_args())) else 1)
