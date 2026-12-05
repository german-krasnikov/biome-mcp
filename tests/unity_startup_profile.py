"""Attribute installed Unity MCP startup phases against the scripted editor peer."""

import sys
import time


def child(launcher, path):
    from importlib import _bootstrap

    sync_functions = {
        "unity_mcp.tools": {"register_all": "register_tools"},
        "unity_mcp.plugins": {"load_plugins": "register_plugins"},
        "unity_mcp.resources": {"register": "register_resources"},
        "unity_mcp.server_filtering": {"install_list_tools_filter": "register_filter"},
    }
    async_functions = {
        "unity_mcp.server_filtering": {
            "discover_port_with_retry": "discover_port",
            "push_catalog": "warm_catalog",
        },
        "unity_mcp.server": {
            "_refresh_tools_cache": "warm_disabled_tools",
            "_warm_alias_cache": "warm_aliases",
            "_warm_cmd_flags": "warm_flags",
            "_refresh_resources": "warm_resources",
        },
    }
    original_load = _bootstrap._find_and_load
    replaced = set()

    def record(label, begin):
        trace.write(f"{label}\t{begin}\t{time.perf_counter_ns()}\n")

    def instrument(container, name, label, asynchronous=False):
        original = getattr(container, name)

        if asynchronous:

            async def wrapped(*args, **kwargs):
                operation = label
                if label == "bridge_rpc":
                    operation += ":" + (args[1] if len(args) > 1 else kwargs["cmd"])
                begin = time.perf_counter_ns()
                try:
                    return await original(*args, **kwargs)
                finally:
                    record(operation, begin)
        else:

            def wrapped(*args, **kwargs):
                begin = time.perf_counter_ns()
                try:
                    return original(*args, **kwargs)
                finally:
                    record(label, begin)

        setattr(container, name, wrapped)

    def load(name, importer):
        label = None
        if name not in sys.modules:
            if name == "unity_mcp.server":
                label = "server_module"
            elif name == "fastmcp" or name.startswith("fastmcp."):
                label = "fastmcp_import"
            else:
                label = "module_import"
        begin = time.perf_counter_ns() if label else None
        module = original_load(name, importer)
        if label:
            record(label, begin)
        if name in replaced:
            return module
        if name in sync_functions or name in async_functions:
            for function, phase in sync_functions.get(name, {}).items():
                instrument(module, function, phase)
            for function, phase in async_functions.get(name, {}).items():
                instrument(module, function, phase, asynchronous=True)
            replaced.add(name)
        elif name == "unity_mcp.bridge.connection_slot":
            instrument(module.ConnectionSlot, "connect", "connect", asynchronous=True)
            replaced.add(name)
        elif name == "unity_mcp.bridge":
            instrument(module.UnityBridge, "send", "bridge_rpc", asynchronous=True)
            replaced.add(name)
        return module

    sys.argv = [launcher]
    with open(launcher, "rb") as source:
        code = compile(source.read(), launcher, "exec")
    with open(path, "w", buffering=1) as trace:
        _bootstrap._find_and_load = load
        start = time.perf_counter_ns()
        trace.write(f"entry\t{start}\t{start}\n")
        try:
            exec(code, {"__name__": "__main__", "__file__": launcher})
        finally:
            _bootstrap._find_and_load = original_load


def intervals_in(spans, start, end):
    """Duration of the union clipped to a containing phase."""
    cursor = start
    duration = 0
    for left, right in sorted(spans):
        left, right = max(left, cursor), min(right, end)
        if right > left:
            duration += right - left
            cursor = right
    return duration


def phases(path, start, initialized, verified):
    from collections import defaultdict

    spans = defaultdict(list)
    for line in path.read_text().splitlines():
        label, left, right = line.split("\t")
        spans[label].append((int(left), int(right)))
    [(entry, _)] = spans["entry"]
    [(_, module_ready)] = spans["server_module"]
    assert start <= entry <= module_ready <= initialized <= verified

    def matching(prefix):
        return [
            span for name, values in spans.items() if name.startswith(prefix) for span in values
        ]

    def groups(prefix, left, right):
        return intervals_in(matching(prefix), left, right)

    imports = matching(("module_import", "fastmcp_import"))
    import_time = intervals_in(imports, entry, module_ready)
    registration_spans = matching("register_")
    registration_inclusive = intervals_in(registration_spans, entry, module_ready)
    import_inside_registration = intervals_in(
        [
            (max(import_start, reg_start), min(import_end, reg_end))
            for reg_start, reg_end in registration_spans
            for import_start, import_end in imports
        ],
        entry,
        module_ready,
    )
    registration = registration_inclusive - import_inside_registration
    discover_port = groups("discover_port", module_ready, initialized)
    connect = groups("connect", module_ready, initialized)
    warmup = groups("warm_", module_ready, initialized)
    bridge_work = groups(("discover_port", "connect", "warm_"), module_ready, initialized)
    assert bridge_work == discover_port + connect + warmup, "overlapping startup labels"
    first_read = groups("bridge_rpc:get_scene_tree", initialized, verified)
    assert registration > 0 and connect > 0 and first_read > 0, "missing profile marker"
    return {
        "launch_to_entry": entry - start,
        "imports": import_time,
        "python_registration": registration,
        "other_module_setup": module_ready - entry - import_time - registration,
        "port_discovery": discover_port,
        "bridge_connect": connect,
        "bridge_warmup": warmup,
        "other_initialize": initialized - module_ready - bridge_work,
        "first_hierarchy_bridge_rpc": first_read,
        "other_first_read": verified - initialized - first_read,
        "fastmcp_import_nested": groups("fastmcp_import", entry, module_ready),
    }


async def run():
    import argparse
    import asyncio
    import json
    import os
    from importlib.metadata import version
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo", type=Path, default=Path(__file__).resolve().parents[2] / "unity-biome-mcp"
    )
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--workers", type=int, default=0)
    args = parser.parse_args()
    if args.pairs < 1 or args.workers < 0:
        parser.error("--pairs must be positive and --workers non-negative")
    sys.path.insert(0, str(args.repo.resolve() / "scripts"))
    from bench_stdio_startup import cpu_load
    from gauntlet.fake_unity_peer import ScriptedUnityPeer

    async def sample(root, instrumented):
        peer = ScriptedUnityPeer(root)
        await peer.start()
        try:
            with cpu_load(args.workers):
                launcher = Path(sys.executable).with_name("unity-biome-mcp")
                trace = root / "startup-profile.tsv"
                params = StdioServerParameters(
                    command=sys.executable if instrumented else str(launcher),
                    args=[
                        "-I",
                        str(Path(__file__).resolve()),
                        "--child",
                        str(launcher),
                        str(trace),
                    ]
                    if instrumented
                    else [],
                    env={
                        "HOME": str(root),
                        "USERPROFILE": str(root),
                        "PATH": os.environ.get("PATH", ""),
                        "UNITY_MCP_TRANSPORT": "stdio",
                        "UNITY_MCP_PORT": str(peer.port),
                        "UNITY_MCP_PROJECT_PATH": str(root),
                        "UNITY_MCP_PROJECT_DIR": str(root),
                        "UNITY_MCP_IDLE_TIMEOUT": "0",
                    },
                )
                start = time.perf_counter_ns()
                async with (
                    asyncio.timeout(90),
                    stdio_client(params) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    initialized = time.perf_counter_ns()
                    hierarchy_calls = peer.count("get_hierarchy")
                    result = await session.call_tool("get_scene_tree", {"depth": 1})
                    verified = time.perf_counter_ns()
                    assert not result.is_error and "Main Camera" in result.content[0].text
                    assert peer.count("get_hierarchy") > hierarchy_calls
                row = {"initialize": initialized - start, "verified_read": verified - start}
                if instrumented:
                    row.update(phases(trace, start, initialized, verified))
                return row
        finally:
            await peer.close()

    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        (root / "Assets").mkdir()
        (root / "Library").mkdir()
        cache = root / ".unity-biome-mcp"
        cache.mkdir()
        (cache / "update_cache.json").write_text(
            json.dumps({"ts": time.time(), "latest": version("unity-biome-mcp")})
        )
        for pair in range(args.pairs):
            for instrumented in (False, True) if pair % 2 == 0 else (True, False):
                raw = await sample(root, instrumented)
                print(
                    json.dumps(
                        {
                            "pair": pair + 1,
                            "workers": args.workers,
                            "instrumented": instrumented,
                            "milliseconds": {
                                key: round(value / 1e6, 3) for key, value in raw.items()
                            },
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        child(*sys.argv[2:])
    else:
        import asyncio

        asyncio.run(run())
