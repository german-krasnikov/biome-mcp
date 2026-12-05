"""Generate Python source from parsed TOOL declarations."""
from __future__ import annotations

import json as _json
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .parser import ParamDecl, ToolDecl

_PY_TYPE = {"str": "str", "int": "int", "float": "float", "bool": "bool", "list": "list"}
JSON_TYPES = {
    "str": "string", "int": "integer", "float": "number",
    "bool": "boolean", "list": "array",
}
_TS_TYPE = {
    "str": "string", "int": "number", "float": "number",
    "bool": "boolean", "list": "any[]",
}


def claim_descriptor_symbol(tool_name: str, seen: dict[str, str]) -> str:
    """Reserve a legacy descriptor symbol without overwriting an earlier TOOL."""
    symbol = tool_name.replace(".", "_").upper()
    if symbol in seen:
        msg = f"descriptor symbol {symbol} collides for TOOL {seen[symbol]!r} and {tool_name!r}"
        raise ValueError(msg)
    seen[symbol] = tool_name
    return symbol


def gen_descriptors(tools: list[ToolDecl]) -> str:
    seen: dict[str, str] = {}
    lines = [
        '"""Generated tool descriptors — DO NOT EDIT."""',
        "from biome_mcp.models.descriptor import CommandDescriptor, CommandEffect, ParamSpec",
        "",
    ]
    for t in tools:
        symbol = claim_descriptor_symbol(t.name, seen)
        ns = t.namespace
        params = ",\n        ".join(_descriptor_param(p) for p in t.params)
        effect = f"CommandEffect.{t.effect.upper()}"
        lines.append(f"{symbol} = CommandDescriptor(")
        lines.append(f'    name="{t.name}",')
        lines.append(f'    namespace="{ns}",')
        lines.append(f"    summary={t.summary!r},")
        if params:
            lines.append(f"    params=(\n        {params},\n    ),")
        else:
            lines.append("    params=(),")
        lines.append(f"    effect={effect},")
        lines.append(f"    batchable={t.batchable},")
        lines.append(f"    blast_radius={t.blast_radius},")
        lines.append(")")
        lines.append("")
    return "\n".join(lines)


def _descriptor_param(p: ParamDecl) -> str:
    parts = [f'"{p.name}", {_PY_TYPE[p.param_type]}']
    parts.append(f"required={p.required}")
    if p.default is not None:
        parts.append(f"default={_coerce_default(p)}")
    parts.append(f"description={p.description!r}")
    return f"ParamSpec({', '.join(parts)})"


def descriptor_default(param_type: str, value: str) -> str | int | float | bool:
    """Convert a validated TOOL default to its descriptor value."""
    if param_type == "int":
        return int(value)
    if param_type == "float":
        return float(value)
    if param_type == "bool":
        return value.lower() in ("true", "yes")
    return value


def _coerce_default(p: ParamDecl) -> str:
    assert p.default is not None
    value = descriptor_default(p.param_type, p.default)
    if isinstance(value, float) and not math.isfinite(value):
        return f"float({str(value)!r})"
    return repr(value)


def gen_schema_init(tools: list[ToolDecl]) -> str:
    lines = [
        '"""Generated schema registry init — DO NOT EDIT."""',
        "",
        "",
        "def init(registry):",
    ]
    for t in tools:
        props = _json_properties(t.params)
        req_names = ", ".join(f'"{p.name}"' for p in t.params if p.required)
        schema = "{"
        schema += '"type": "object", '
        schema += f'"properties": {props}, '
        schema += f'"required": [{req_names}], '
        schema += '"additionalProperties": False'
        schema += "}"
        summary = _json.dumps(t.summary, ensure_ascii=False)
        lines.append(f"    registry.capture(\"{t.name}\", {schema}, {summary})")
    return "\n".join(lines) + "\n"


def _json_properties(params: list[ParamDecl]) -> str:
    parts = []
    for p in params:
        jtype = JSON_TYPES[p.param_type]
        desc_json = _json.dumps(p.description, ensure_ascii=False)
        entry = f'"{p.name}": {{"type": "{jtype}", "description": {desc_json}}}'
        parts.append(entry)
    return "{" + ", ".join(parts) + "}"


def gen_client_stubs_py(tools: list[ToolDecl]) -> str:
    lines = [
        '"""Generated typed client stubs — DO NOT EDIT."""',
        "from __future__ import annotations",
        "from typing import Any",
        "from biome_mcp.models.result import CommandResult",
        "",
    ]
    for t in tools:
        fn_name = t.name.replace(".", "_")
        params = _stub_params_py(t.params)
        lines.append(f"async def {fn_name}({params}) -> CommandResult:")
        lines.append(f'    """{t.summary}."""')
        lines.append("    ...")
        lines.append("")
    return "\n".join(lines)


def _stub_params_py(params: list[ParamDecl]) -> str:
    parts = ["*"]
    for p in params:
        py_type = _PY_TYPE[p.param_type]
        if p.required:
            parts.append(f"{p.name}: {py_type}")
        else:
            default = _coerce_default(p) if p.default is not None else "None"
            parts.append(f"{p.name}: {py_type} = {default}")
    return ", ".join(parts)


def gen_client_stubs_ts(tools: list[ToolDecl]) -> str:
    lines = [
        "// Generated typed client stubs — DO NOT EDIT.",
        "",
        "interface CommandResult { status: string; text: string; data?: any; }",
        "",
    ]
    for t in tools:
        fn_name = t.name.replace(".", "_")
        params = _stub_params_ts(t.params)
        lines.append(f"/** {t.summary}. */")
        lines.append(f"declare function {fn_name}(args: {{ {params} }}): Promise<CommandResult>;")
        lines.append("")
    return "\n".join(lines)


def _stub_params_ts(params: list[ParamDecl]) -> str:
    parts = []
    for p in params:
        ts_type = _TS_TYPE[p.param_type]
        opt = "" if p.required else "?"
        parts.append(f"{p.name}{opt}: {ts_type}")
    return "; ".join(parts)


def gen_batch_examples(tools: list[ToolDecl]) -> str:
    """Generate batch DSL examples showing variable binding and multi-step flows."""
    from collections import defaultdict

    by_ns: dict[str, list[ToolDecl]] = defaultdict(list)
    for t in tools:
        by_ns[t.namespace].append(t)

    lines = [
        "# Example batch script",
        "# Use $label or $label.field to reference previous results",
        "",
    ]
    for _ns, group in by_ns.items():
        if len(group) >= 2:
            a, b = group[0], group[1]
            a_params = " ".join(f"{p.name}=x" for p in a.params if p.required)
            b_ref_param = next((p for p in b.params if not p.required), None)
            ref = f" {b_ref_param.name}=$s1.{a.params[0].name}" if b_ref_param and a.params else ""
            b_params = " ".join(f"{p.name}=x" for p in b.params if p.required)
            lines.append(f"s1: {a.name} {a_params}".rstrip())
            lines.append(f"{b.name} {b_params}{ref}".rstrip())
        else:
            t = group[0]
            params = " ".join(f"{p.name}=x" for p in t.params if p.required)
            lines.append(f"{t.name} {params}".rstrip())
        lines.append("")
    return "\n".join(lines)


def gen_help_text(tools: list[ToolDecl]) -> str:
    blocks = []
    for t in tools:
        lines = [f"== {t.name} ==", t.summary]
        if t.effect != "read":
            lines[-1] += f" [{t.effect.upper()}]"
        params = []
        for p in t.params:
            star = "*" if p.required else ""
            default = f"={p.default}" if p.default is not None else ""
            jtype = JSON_TYPES[p.param_type]
            params.append(f"{p.name}{star}:{jtype}{default}")
        if params:
            lines.append("Params: " + " ".join(params))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"
