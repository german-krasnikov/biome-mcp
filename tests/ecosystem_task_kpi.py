"""Measure full read and reversible edit tasks in Codex against installed stdio adapters."""

import argparse
import asyncio
import json
import shutil
import sys
import time
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from uuid import uuid4

from tests.model_task_efficiency import host_version, run_stdio_host
from tests.model_task_scoring import USAGE_FIELDS, parse_answer

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PREFIX = "Use only the engine MCP tools. Return only JSON with one key, value. "


def browser_response(tool, args, result):
    if tool != "command" or 'selector="#status"' not in args.get("command", ""):
        return None
    if args["command"].startswith("core.dom.read "):
        return "read"
    if args["command"].startswith("core.input.click "):
        return "edit"
    return None


def evidence(lines, classify):
    usage = None
    actions = []
    calls = []
    other_actions = []
    errors = retries = pending = 0
    failed_operations = set()
    for line in lines:
        event = json.loads(line)
        if event["type"] == "turn.completed":
            usage = {k: event.get("usage", {}).get(k) for k in USAGE_FIELDS}
        if event["type"] not in {"item.started", "item.completed"}:
            continue
        item = event["item"]
        if item["type"] != "mcp_tool_call" or item.get("server") != "engine":
            if item["type"] not in {"agent_message", "reasoning"}:
                other_actions.append(item["type"])
            continue
        if event["type"] == "item.started":
            pending += 1
            continue
        pending -= 1
        tool = item["tool"]
        args = item.get("arguments") or {}
        result = item.get("result") or {}
        rendered = json.dumps(result, ensure_ascii=False)
        calls.append(tool)
        operation = (tool, args.get("action", ""), classify(tool, args, result))
        if operation in failed_operations:
            retries += 1
            failed_operations.remove(operation)
        failed = (
            item.get("error")
            or item.get("status") != "completed"
            or result.get("isError")
            or result.get("is_error")
            or "status:error" in rendered
            or "status:failed" in rendered
        )
        errors += bool(failed)
        if failed:
            failed_operations.add(operation)
        if not failed and (action := classify(tool, args, result)):
            actions.append((action, rendered))
    return usage, actions, calls, errors, pending, other_actions, retries


def ordered(actions, steps):
    for action, text in actions:
        if steps and action == steps[0][0] and steps[0][1] in text:
            steps = steps[1:]
    return not steps


async def task(args, name, prompt, expected, steps, classify, server_args, env, verify=None):
    with TemporaryDirectory() as work:
        started = time.monotonic()
        lines, answer, code, failure = await run_stdio_host(
            args,
            PREFIX + prompt,
            Path(work).resolve(),
            server_args,
            env,
        )
    if args.diagnostics:
        for line in lines:
            event = json.loads(line)
            item = event.get("item", {})
            if event["type"] == "item.completed" and item.get("type") == "mcp_tool_call":
                print(
                    item.get("tool"),
                    str(item.get("result") or item.get("error"))[:240],
                    file=sys.stderr,
                )
    oracle = await verify() if verify else None
    elapsed = time.monotonic() - started
    usage, actions, calls, errors, pending, other_actions, retries = evidence(lines, classify)
    confirmed = ordered(actions, steps)
    success = (
        not code
        and not pending
        and not other_actions
        and confirmed
        and oracle is not False
        and parse_answer(answer) == {"value": expected}
    )
    row = {
        "task": name,
        "success": success,
        "confirmed": confirmed,
        "usage": usage,
        "calls": calls,
        "tool_errors": errors,
        "unfinished_calls": pending,
        "other_actions": other_actions,
        "oracle": oracle,
        "retries_after_tool_error": retries,
        "help_calls": sum(
            name
            in {
                "catalog",
                "tool_help",
                "discover_tools",
                "help",
                "unity_help",
                "resolve_tool_schema",
            }
            for name in calls
        ),
        "seconds": round(elapsed, 2),
        "host_error": failure,
    }
    print(json.dumps(row), flush=True)
    return success and usage is not None


async def browser(args):
    with TemporaryDirectory() as fixture:
        root = Path(fixture).resolve()
        src, dst = "Ready-" + token_hex(4), "Done-" + token_hex(4)
        transitions = []
        (root / "fixture.html").write_text(f"""<!doctype html>
<title>DOM status fixture</title>
<button id="status">{src}</button>
<script>
const statusButton = document.querySelector('#status');
statusButton.onclick = () => {{
    statusButton.textContent = statusButton.textContent === '{src}' ? '{dst}' : '{src}';
    navigator.sendBeacon('/observed/' + statusButton.textContent);
}};
</script>
""")

        async def serve(reader, writer):
            try:
                request = await reader.readuntil(b"\r\n\r\n")
                method, path, _ = request.split(b" ", 2)
                if method == b"POST" and path in {
                    f"/observed/{src}".encode(),
                    f"/observed/{dst}".encode(),
                }:
                    transitions.append(path.decode().rsplit("/", 1)[1])
                    writer.write(b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n")
                elif path != b"/fixture.html":
                    writer.write(
                        b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                    )
                else:
                    page = (root / "fixture.html").read_bytes()
                    writer.write(
                        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n"
                        + f"Content-Length: {len(page)}\r\n\r\n".encode()
                        + page
                    )
                await writer.drain()
            except asyncio.IncompleteReadError:
                # Chrome may preconnect and close sockets before sending a request.
                pass
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            setup = (
                f"Launch the configured headless browser, create a session, and open "
                f"http://127.0.0.1:{port}/fixture.html. Use individual command calls on the page, "
                'using core.dom.read selector="#status" fields=["text"] to read and '
                'core.input.click selector="#status" to click if needed. '
            )
            env = {
                "BIOME_CHROME_PATH": str(args.chrome),
                "BIOME_ARTIFACT_ROOT": str(root / "artifacts"),
            }

            async def no_edit():
                return not transitions

            async def restored():
                return transitions == [dst, src]

            read = await task(
                args,
                "read",
                setup + "Read #status and return its text.",
                src,
                [("read", src)],
                browser_response,
                [],
                env,
                no_edit,
            )
            edit = await task(
                args,
                "edit",
                setup + "Read #status, click it once, read the changed text in a "
                "separate call, click again to restore it, and verify the restored text in a "
                "separate read. Return the changed text.",
                dst,
                [("read", src), ("edit", ""), ("read", dst), ("edit", ""), ("read", src)],
                browser_response,
                [],
                env,
                restored,
            )
    return read and edit


async def bridge_call(port, command, *, envelope=False, **arguments):
    request = json.dumps({"id": uuid4().hex, "cmd": command, "args": arguments}).encode()
    async with asyncio.timeout(10):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            writer.write(len(request).to_bytes(4, "big") + request)
            await writer.drain()
            length = int.from_bytes(await reader.readexactly(4), "big")
            if length > 1024 * 1024:
                raise RuntimeError("Unexpected editor frame size")
            result = json.loads(await reader.readexactly(length))
            if not result.get("ok"):
                raise RuntimeError(result)
            return result if envelope else result["data"]
        finally:
            writer.close()
            await writer.wait_closed()


async def native(args):
    async def invoke(command, **arguments):
        return await bridge_call(args.port, command, **arguments)

    if args.engine == "godot":
        identity = Path(await invoke("editor", action="project_path")).resolve()
        wire_read, wire_edit = "get_scene_tree", "rename_node"
        env = {"GODOT_MCP_PORT": str(args.port), "GODOT_MCP_HOST": "127.0.0.1"}
        root, old, sibling, name_argument = "KPIFixture", "Marker_f8a1c9", None, "new_name"
    else:
        config = json.loads((args.project / "Library/MCP_Port.json").read_text())
        if config["port"] != args.port:
            raise RuntimeError("Requested port does not match the disposable Unity project")
        hello = await invoke("client_hello", envelope=True)
        identity = Path(hello["projectPath"]).resolve()
        wire_read, wire_edit = "get_hierarchy", "rename_object"
        env = {
            "UNITY_MCP_PORT": str(args.port),
            "UNITY_MCP_HOST": "127.0.0.1",
            "UNITY_MCP_PROJECT_DIR": str(identity),
            "UNITY_MCP_PROJECT_PATH": str(identity),
        }
        root, old, sibling, name_argument = "QuickScene", "Obj1", "Obj2", "name"

    if identity != args.project:
        raise RuntimeError("Editor identity does not match the disposable project")
    new = "Edited_" + token_hex(4)
    baseline = str(await invoke(wire_read, depth=2))
    if not all(name in baseline for name in [root, old] + ([sibling] if sibling else [])):
        raise RuntimeError("The required disposable fixture scene is not active")

    def classify(tool, arguments, result):
        if tool == "get_scene_tree":
            return "read"
        if tool == "rename_node" and arguments.get(name_argument) == new:
            return "edit"
        if args.engine == "unity" and tool == "execute_batch":
            commands = arguments.get("commands", "").strip().splitlines()
            if len(commands) == 1 and commands[0].startswith("rename_node "):
                text = json.dumps(result)
                if new in commands[0] and new in text:
                    return "edit"
        return None

    async def verify_old():
        return str(await invoke(wire_read, depth=2)) == baseline

    async def verify_new():
        return str(await invoke(wire_read, depth=2)) == baseline.replace(old, new)

    description = (
        f"Read the currently open {root} scene hierarchy and return the name of its only child."
        if sibling is None
        else f"Read the currently open {root} scene hierarchy and return the name of the first "
        f"child under the {root} root GameObject."
    )
    server_args = ["serve"] if args.engine == "godot" else []
    if args.task != "edit":
        read = await task(
            args,
            "read",
            description,
            old,
            [("read", old)],
            classify,
            server_args,
            env,
            verify_old,
        )
        if not read or args.task == "read":
            return read

    edit_hint = (
        "If rename_node is not exposed directly, run only that rename through execute_batch, "
        "then verify in a separate hierarchy call. Do not use execute_code. "
        if args.engine == "unity"
        else ""
    )
    try:
        edit = await task(
            args,
            "edit",
            f"First read the hierarchy and confirm the open scene has the {root} root "
            f"and child {old}. Stop if either is missing. Then rename that child to {new}. "
            + edit_hint
            + "Verify it by reading the live scene hierarchy in a separate call after the edit. "
            "Leave the new name in place for an independent read and return "
            "the name you observed.",
            new,
            [("read", old), ("edit", ""), ("read", new)],
            classify,
            server_args,
            env,
            verify_new,
        )
    finally:
        if await verify_new():
            path = new if args.engine == "godot" else f"/{root}/{new}"
            await invoke(wire_edit, path=path, **{name_argument: old})
        restored = await verify_old()
        print(json.dumps({"restored": restored}), flush=True)
    return edit and restored


async def run(args):
    print(
        json.dumps(
            {
                "engine": args.engine,
                "host": await host_version(args.host),
                "model": args.model,
                "reasoning_effort": "low",
                "profile": "installed default",
            }
        ),
        flush=True,
    )
    return await (browser(args) if args.engine == "browser" else native(args))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["browser", "godot", "unity"])
    parser.add_argument("--task", choices=["read", "edit", "both"], default="both")
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--project", type=Path, help="Disposable native project path")
    parser.add_argument("--port", type=int, help="Explicit disposable editor port")
    parser.add_argument("--chrome", type=Path, default=CHROME)
    parser.add_argument("--host", default=shutil.which("codex") or "codex")
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--timeout", type=int, default=180)
    opts = parser.parse_args()
    opts.cli = opts.cli.resolve(strict=True)
    if opts.task != "both" and opts.engine == "browser":
        parser.error("Browser requires both tasks")
    if opts.engine != "browser":
        if opts.project is None or opts.port is None:
            parser.error("--project and --port are required for native engines")
        opts.project = opts.project.resolve(strict=True)
        if not opts.project.is_relative_to(Path("/tmp").resolve()):
            parser.error("Use a disposable project inside /tmp")
    sys.exit(0 if asyncio.run(run(opts)) else 1)
