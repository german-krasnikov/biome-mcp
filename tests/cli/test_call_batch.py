"""S22-S26: call, batch handlers and exit codes."""
from __future__ import annotations

import io
from unittest.mock import patch

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from biome_mcp.cli.app import BiomeCLI
from biome_mcp.cli.generic import exit_code_for
from biome_mcp.cli.provider import MCPToolProvider
from biome_mcp.errors import BiomeError, ErrorCode
from biome_mcp.models.result import CommandResult, CommandStatus
from tests.cli.conftest import FakeToolProvider, run_cmd

# --- Call S22-S23 ---


def test_s22_call_passes_kv_to_provider() -> None:
    """S22: call subcommand parses kv and calls provider."""
    results = {"animator": CommandResult.ok("done")}
    out, err, code = run_cmd(
        ["call", "animator", "action=get", "path=/Player"], results=results
    )
    assert code == 0


def test_s23_call_output_passthrough() -> None:
    """S23: result.text printed as-is."""
    results = {"animator": CommandResult.ok("raw output here")}
    out, err, code = run_cmd(
        ["call", "animator", "action=get", "path=/Player"], results=results,
    )
    assert code == 0
    assert "raw output here" in out


def test_s23_call_truncation_note() -> None:
    """S23: append truncation note when result.complete is False."""
    result = CommandResult(status=CommandStatus.OK, text="partial text", complete=False)
    out, err, code = run_cmd(
        ["call", "animator", "action=get", "path=/Player"],
        results={"animator": result},
    )
    assert "truncated" in out.lower()
    assert code == 0


def test_s22_call_unknown_tool_nonzero() -> None:
    """S22: unknown tool → non-zero exit."""
    out, err, code = run_cmd(["call", "unknown_tool"])
    assert code != 0


# --- Batch S24-S25 ---


def test_s24_batch_two_commands_ok() -> None:
    """S24: batch two commands, both OK → exit 0 with prefixed output."""
    results = {
        "scene_inspect": CommandResult.ok("42 objects"),
        "animator": CommandResult.ok("state added"),
    }
    dsl = "scene_inspect\nanimator"
    out, err, code = run_cmd(["batch", dsl], results=results)
    assert code == 0
    assert "scene_inspect" in out
    assert "animator" in out


def test_s25_batch_unknown_tool_nonzero() -> None:
    """S25: batch with unknown tool → non-zero exit."""
    out, err, code = run_cmd(["batch", "totally_unknown_tool"])
    assert code != 0


def test_batch_stdin() -> None:
    """batch --stdin reads DSL from stdin."""
    results = {"scene_inspect": CommandResult.ok("42")}
    with patch("sys.stdin", io.StringIO("scene_inspect")):
        out, err, code = run_cmd(["batch", "--stdin"], results=results)
    assert code == 0
    assert "42" in out


# --- Exit codes S26 ---


def test_s26_exit_code_ok() -> None:
    assert exit_code_for(None) == 0


def test_s26_exit_code_command_not_found() -> None:
    assert exit_code_for(BiomeError(ErrorCode.COMMAND_NOT_FOUND, "")) == 2


def test_s26_exit_code_invalid_arguments() -> None:
    assert exit_code_for(BiomeError(ErrorCode.INVALID_ARGUMENTS, "")) == 3


def test_s26_exit_code_permission_denied() -> None:
    assert exit_code_for(BiomeError(ErrorCode.PERMISSION_DENIED, "")) == 4


def test_s26_exit_code_timeout() -> None:
    assert exit_code_for(BiomeError(ErrorCode.TIMEOUT, "")) == 5


def test_s26_exit_code_connection_lost() -> None:
    assert exit_code_for(BiomeError(ErrorCode.CONNECTION_LOST, "")) == 6


def test_s26_exit_code_internal_error() -> None:
    assert exit_code_for(BiomeError(ErrorCode.INTERNAL_ERROR, "")) == 1


def test_s26_exit_code_cancelled() -> None:
    assert exit_code_for(BiomeError(ErrorCode.CANCELLED, "")) == 130


def test_batch_handler_uses_registered_program_in_diagnostics(capsys):
    from biome_mcp.cli.generic import make_batch_handler
    cli = BiomeCLI(FakeToolProvider())
    cli.add("execute_batch", make_batch_handler(cli.provider, prog="execute_batch"))

    for name in ("batch", "execute_batch"):
        with pytest.raises(SystemExit) as exc:
            cli.dispatch_one([name, "--unknown-option"])
        assert exc.value.code == 2
        diagnostic = capsys.readouterr().err
        assert f"usage: {name} " in diagnostic
        assert f"{name}: error: unrecognized arguments: --unknown-option" in diagnostic
        assert cli.dispatch_one([name, "scene_inspect not-a-key-value"]) == 3
        assert capsys.readouterr().err.startswith(f"error: {name}: ")
        assert cli.dispatch_one([name, "unknown_tool"]) == 1
        assert capsys.readouterr().err.startswith(f"error: {name}[1]: unknown_tool: ")


@pytest.mark.parametrize(
    ("argv", "expected_stdout", "expected_code"),
    [
        (["call", "fact"], "observed\n", 0),
        (["call", "fact", "fail=true"], "controlled failure\n", 1),
        (["batch", "fact\nfact"], "fact: observed\nfact: observed\n", 0),
        (["batch", "fact\nfact fail=true"], "fact: observed\nfact: controlled failure\n", 1),
        (
            ["batch", "fact\nfact fail=true\nfact"],
            "fact: observed\nfact: controlled failure\nfact: observed\n",
            1,
        ),
    ],
)
def test_native_fastmcp_results_reach_process_exit(
    argv, expected_stdout, expected_code, capsys,
) -> None:
    server = FastMCP("status-control")

    @server.tool
    def fact(fail: bool = False) -> str:
        if fail:
            raise ToolError("controlled failure")
        return "observed"

    with pytest.raises(SystemExit) as exc:
        BiomeCLI(MCPToolProvider(server)).dispatch(argv)

    assert capsys.readouterr().out == expected_stdout
    assert exc.value.code == expected_code


@pytest.mark.parametrize(
    ("result", "expected_code"),
    [
        (CommandResult(CommandStatus.OK, "observed"), 0),
        (CommandResult(CommandStatus.INVALID_ARGS, "invalid"), 3),
        (CommandResult(CommandStatus.FAILED, "no evidence", complete=False), 1),
        (CommandResult.error(ErrorCode.PERMISSION_DENIED, "denied"), 4),
        (CommandResult.cancelled("cancelled"), 130),
        (CommandResult.timed_out("timed out"), 5),
        (CommandResult(CommandStatus.UNKNOWN, "outcome unknown"), 1),
        (
            CommandResult(
                CommandStatus.UNKNOWN, "delivery unknown", error_code=ErrorCode.CONNECTION_LOST,
            ),
            6,
        ),
        (
            CommandResult(
                CommandStatus.PENDING_INPUT,
                "task=42; continue with answer=yes",
                data={"task_id": 42, "continuation": "answer=yes"},
            ),
            1,
        ),
        (CommandResult.ok("task=42; status=failed", data={"status": "failed"}), 0),
        (CommandResult.ok("history: task=42 failed"), 0),
    ],
)
@pytest.mark.parametrize("route", ["call", "batch"])
def test_exit_uses_operation_outcome_and_preserves_output(result, expected_code, route):
    out, err, code = run_cmd([route, "scene_inspect"], results={"scene_inspect": result})

    expected_output = result.text + "\n"
    if route == "call" and not result.complete:
        expected_output += "[truncated — use compress=true or reduce scope]\n"
    assert (out, err, code) == (expected_output, "", expected_code)


def test_batch_keeps_first_nonzero_exit_and_does_not_repeat_unknown_delivery(capsys):
    provider = FakeToolProvider(
        results={
            "collider_mesh": CommandResult(
                CommandStatus.UNKNOWN, "delivery unknown", error_code=ErrorCode.CONNECTION_LOST,
            ),
            "scene_inspect": CommandResult.cancelled("cancelled"),
            "scene_diff": CommandResult.ok("observed"),
        }
    )
    with patch.object(provider, "call_tool_sync", wraps=provider.call_tool_sync) as call:
        code = BiomeCLI(provider).dispatch_one(
            ["batch", "collider_mesh\nscene_inspect\nscene_diff"]
        )

    assert [entry.args[0] for entry in call.call_args_list] == [
        "collider_mesh",
        "scene_inspect",
        "scene_diff",
    ]
    assert capsys.readouterr() == (
        "collider_mesh: delivery unknown\nscene_inspect: cancelled\nscene_diff: observed\n",
        "",
    )
    assert code == 6
