"""Synchronous CLI access to a native Biome FastMCP server."""
from __future__ import annotations

import asyncio
import json
from contextlib import nullcontext
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError, ValidationError
from fastmcp.tools import InputRequiredToolResult

from biome_mcp.cli.app import ToolInfo
from biome_mcp.errors import BiomeError, ErrorCode
from biome_mcp.hooks import run_post_hooks
from biome_mcp.mcp.compose import CompactMCP
from biome_mcp.models.result import CommandResult, CommandStatus


def _extract_effect(tool: Any) -> str | None:
    ann = getattr(tool, "annotations", None)
    if ann is None:
        return None
    if getattr(ann, "read_only_hint", False):
        return "read"
    if getattr(ann, "destructive_hint", False):
        return "delete"
    return "write"


def _extract_namespace(name: str) -> str:
    for sep in ("_", "."):
        if sep in name:
            return name.split(sep)[0]
    return name


class MCPToolProvider:
    """Wraps CompactMCP, adds hooks, circuit breaker, and metrics."""

    def __init__(
        self,
        mcp: FastMCP,
        *,
        metrics: Any = None,
        circuit_breaker: Any = None,
        registry: Any = None,
    ) -> None:
        self._mcp = mcp
        self._metrics = metrics
        self._cb = circuit_breaker
        self._registry = registry
        self._tools_cache: list[ToolInfo] | None = None

    def list_tools(self) -> list[ToolInfo]:
        if self._tools_cache is None:
            listing = (
                self._mcp.list_registered_tools if isinstance(self._mcp, CompactMCP)
                else self._mcp.list_tools
            )
            self._tools_cache = [
                self._make_tool_info(tool.name, tool)
                for tool in asyncio.run(listing())
            ]
        return self._tools_cache

    def get_tool(self, name: str) -> ToolInfo | None:
        """Resolve one visible tool without listing the catalog."""
        tool = asyncio.run(self._mcp.get_tool(name))
        if tool is None:
            return None
        return self._make_tool_info(name, tool)

    def _cb_reject(self) -> CommandResult | None:
        if self._cb is not None and not self._cb.allow_request():
            return CommandResult.error(
                ErrorCode.CONNECTION_LOST,
                f"circuit open, retry in {self._cb.remaining():.0f}s",
            )
        return None

    def _cb_ok(self, response: str | CommandResult) -> CommandResult:
        if self._cb is not None:
            self._cb.record_success()
        # Adapter overrides can still return their ordinary text response.
        return response if isinstance(response, CommandResult) else CommandResult.ok(response)

    def _cb_fail(self, exc: Exception) -> CommandResult:
        if self._cb is not None:
            self._cb.record_failure()
        if isinstance(exc, BiomeError):
            return CommandResult.error(exc.code, exc.message)
        if isinstance(exc, ValidationError):
            return CommandResult(
                CommandStatus.INVALID_ARGS, str(exc), error_code=ErrorCode.INVALID_ARGUMENTS,
            )
        if isinstance(exc, NotFoundError):
            return CommandResult.error(ErrorCode.COMMAND_NOT_FOUND, str(exc))
        if isinstance(exc, TimeoutError):
            return CommandResult.timed_out(str(exc))
        if isinstance(exc, (ConnectionError, EOFError)):
            return CommandResult.error(ErrorCode.CONNECTION_LOST, str(exc))
        return CommandResult.error(ErrorCode.INTERNAL_ERROR, str(exc))

    def call_tool_sync(self, name: str, args: dict[str, Any]) -> CommandResult:
        try:
            asyncio.get_running_loop()
            raise BiomeError(
                ErrorCode.INTERNAL_ERROR,
                "CLI called from async context — use await directly",
            )
        except RuntimeError:
            pass

        reject = self._cb_reject()
        if reject is not None:
            return reject

        ctx = self._metrics.timer(f"cli.{name}") if self._metrics else nullcontext()
        try:
            with ctx:
                response = asyncio.run(self._call_async(name, args))
            return self._cb_ok(response)
        except Exception as exc:
            return self._cb_fail(exc)

    async def call_tool_async(self, name: str, args: dict[str, Any]) -> CommandResult:
        """Async variant used by follow mode — does not create a new event loop."""
        reject = self._cb_reject()
        if reject is not None:
            return reject
        try:
            response = await self._call_async(name, args)
            return self._cb_ok(response)
        except Exception as exc:
            return self._cb_fail(exc)

    async def _call_async(self, name: str, args: dict[str, Any]) -> str | CommandResult:
        raw = await self._mcp.call_tool(name, args)
        if isinstance(raw, InputRequiredToolResult):
            # This in-process result has not crossed FastMCP's wire boundary.
            # Expose only identifiers and request kinds, never continuation state or metadata.
            pending = raw.input_required
            request = {
                "resultType": pending.result_type,
                "inputRequests": {
                    request_id: {"method": item.method}
                    for request_id, item in (pending.input_requests or {}).items()
                },
            }
            hint = "Continuation is not supported by this CLI. Use an MCP client."
            return CommandResult(
                status=CommandStatus.PENDING_INPUT,
                text=json.dumps(
                    {**request, "hint": hint}, ensure_ascii=False, separators=(",", ":"),
                ),
                data=request,
                hint=hint,
            )
        text = "\n".join(
            item.text if hasattr(item, "text") else item.model_dump_json(by_alias=True)
            for item in raw.content
        )
        if raw.is_error:
            raise BiomeError(ErrorCode.INTERNAL_ERROR, text)
        return await run_post_hooks(name, args, text, None)

    def _make_tool_info(self, name: str, tool: Any) -> ToolInfo:
        info: ToolInfo = {
            "name": name,
            "description": getattr(tool, "description", "") or "",
            "input_schema": dict(getattr(tool, "parameters", {})),
        }
        effect = _extract_effect(tool)
        if effect is not None:
            info["effect"] = effect
        ns = _extract_namespace(name)
        info["namespace"] = ns
        return info
