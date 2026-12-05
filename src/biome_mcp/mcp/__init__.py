"""FastMCP server integration."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fastmcp import Context
    from fastmcp.exceptions import ToolError

__all__ = ["Context", "ToolError"]


def __getattr__(name: str) -> Any:
    if name == "Context":
        from fastmcp import Context

        return Context
    if name == "ToolError":
        from fastmcp.exceptions import ToolError

        return ToolError
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
