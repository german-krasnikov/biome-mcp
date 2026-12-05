"""--follow polling loop for the CLI call subcommand."""
from __future__ import annotations

import asyncio
import json
import math
import sys
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, TextIO

from biome_mcp.errors import BiomeError, ErrorCode
from biome_mcp.models.result import CommandResult, CommandStatus

if TYPE_CHECKING:
    from biome_mcp.cli.follow_policy import FollowPolicy


def parse_interval(value: str) -> float:
    """Parse "10s" or "2m" → float seconds. Raises ValueError on bad input."""
    if not value:
        raise ValueError("interval must be like '10s' or '2m'")
    if value[-1] not in ("s", "m"):
        raise ValueError(f"unrecognised interval {value!r}, expected e.g. '10s' or '2m'")
    try:
        interval = float(value[:-1]) * (60.0 if value[-1] == "m" else 1.0)
    except ValueError as exc:
        raise ValueError(f"unrecognised interval {value!r}, expected e.g. '10s' or '2m'") from exc
    if not math.isfinite(interval) or interval < 0:
        raise ValueError("poll interval must be finite and nonnegative")
    return interval


def _default_format_line(poll: int, result: CommandResult, is_final: bool) -> str:
    line: dict = {
        "poll": poll,
        "status": str(result.status),
        "text": result.text,
        "ts": time.time(),
    }
    if is_final:
        line["complete"] = True
    return json.dumps(line)


async def follow_loop(
    call_async: Callable[[str, dict], Awaitable[CommandResult]],
    name: str,
    args: dict,
    interval: float,
    max_polls: int | None = None,
    policy: FollowPolicy | None = None,
    out: TextIO | None = None,
) -> int:
    """Poll a read-only query that the caller has already gated.

    A successful read at the poll limit completes the sampling session, not
    the underlying task. A failed read consumes an attempt too.
    """
    from biome_mcp.cli.follow_policy import FollowPolicy as _FP
    from biome_mcp.cli.handlers import _exit_code_for_result

    if out is None:
        out = sys.stdout
    if policy is None:
        policy = _FP()

    # Clamp interval to policy bounds
    lo, hi = policy.interval_bounds
    interval = max(lo, min(hi, interval))

    poll = 0
    consecutive_errors = 0

    try:
        while True:
            poll += 1

            # Execute poll with optional timeout
            try:
                if policy.poll_timeout is not None:
                    result = await asyncio.wait_for(
                        call_async(name, args), timeout=policy.poll_timeout
                    )
                else:
                    result = await call_async(name, args)
            except TimeoutError:
                result = CommandResult.timed_out("poll timed out")
            except BiomeError as exc:
                result = CommandResult.error(exc.code, exc.message)

            at_limit = max_polls is not None and poll >= max_polls
            exit_code = _exit_code_for_result(result)
            if exit_code:
                consecutive_errors += 1
                retry = (
                    result.status == CommandStatus.FAILED
                    and exit_code == 1
                    and result.error_code != ErrorCode.UNKNOWN
                    and not at_limit
                    and consecutive_errors <= policy.max_retries
                )
                fmt = policy.format_line
                if fmt is not None:
                    print(fmt(poll, result, False), file=out, flush=True)
                else:
                    line: dict = {
                        "poll": poll,
                        "status": str(result.status),
                        "text": result.text,
                        "ts": time.time(),
                        "error": True,
                    }
                    if retry:
                        line["retry"] = consecutive_errors
                    print(json.dumps(line), file=out, flush=True)
                if not retry:
                    return exit_code
                await asyncio.sleep(interval)
                continue

            consecutive_errors = 0
            done = policy.is_done(result) or at_limit
            fmt = policy.format_line
            if fmt is not None:
                line_str = fmt(poll, result, done)
            else:
                line_str = _default_format_line(poll, result, done)
            print(line_str, file=out, flush=True)
            if done:
                return 0
            await asyncio.sleep(interval)

    except (KeyboardInterrupt, asyncio.CancelledError):
        print(
            json.dumps({
                "poll": poll, "status": "interrupted",
                "text": "", "interrupted": True, "ts": time.time(),
            }),
            file=out,
            flush=True,
        )
        return 130
