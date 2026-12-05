"""S2, S3, S6: codegen tests."""
from __future__ import annotations

import pytest

from biome_mcp.dsl.codegen import (
    gen_batch_examples,
    gen_client_stubs_py,
    gen_client_stubs_ts,
    gen_descriptors,
    gen_help_text,
    gen_schema_init,
)
from biome_mcp.dsl.parser import parse_tools
from biome_mcp.models.descriptor import CommandDescriptor
from biome_mcp.schema_registry import SchemaRegistry

_SRC = """\
TOOL scene.inspect "Inspect scene hierarchy" read BATCHABLE
  PARAM path REQUIRED str "object path filter"
  PARAM depth int DEFAULT 3 "max tree depth"
END

TOOL scene.set_active "Activate object" write BLAST 2
  PARAM path REQUIRED str "object path"
  PARAM active REQUIRED bool "new active state"
END
"""


def _tools():
    return parse_tools(_SRC)


def test_s2_descriptors_required_param() -> None:
    out = gen_descriptors(_tools())
    assert "SCENE_INSPECT = CommandDescriptor(" in out
    assert 'name="scene.inspect"' in out
    assert 'namespace="scene"' in out
    assert "required=True" in out
    assert "required=False" in out
    assert "CommandEffect.READ" in out


@pytest.mark.parametrize(("first", "second", "symbol"), [
    ("scene.inspect", "scene_inspect", "SCENE_INSPECT"),
    ("scene.inspect.detail", "scene_inspect.detail", "SCENE_INSPECT_DETAIL"),
])
def test_descriptor_codegen_rejects_python_symbol_collision(
    first: str, second: str, symbol: str,
) -> None:
    tools = parse_tools(f'TOOL {first} "a" read\nEND\nTOOL {second} "b" write\nEND')
    with pytest.raises(ValueError) as error:
        gen_descriptors(tools)
    assert symbol in str(error.value)
    assert repr(first) in str(error.value)
    assert repr(second) in str(error.value)


def test_descriptor_codegen_preserves_every_noncolliding_name_and_effect() -> None:
    namespace: dict = {}
    exec(gen_descriptors(_tools()), namespace)  # noqa: S102
    descriptors = {
        symbol: (value.name, value.effect.value)
        for symbol, value in namespace.items()
        if isinstance(value, CommandDescriptor)
    }
    assert descriptors == {
        "SCENE_INSPECT": ("scene.inspect", "read"),
        "SCENE_SET_ACTIVE": ("scene.set_active", "write"),
    }


def test_s2_schema_required_list() -> None:
    out = gen_schema_init(_tools())
    assert '"required": ["path"]' in out


def test_s3_default_in_descriptor() -> None:
    out = gen_descriptors(_tools())
    assert "default=3" in out


def test_s3_schema_no_default_in_required() -> None:
    out = gen_schema_init(_tools())
    assert 'registry.capture("scene.inspect"' in out
    assert '"integer"' in out


def test_s5_batchable_blast_roundtrip() -> None:
    out = gen_descriptors(_tools())
    assert "batchable=True" in out
    assert "batchable=False" in out
    assert "blast_radius=2" in out
    assert "blast_radius=0" in out


def test_s6_help_text_format() -> None:
    out = gen_help_text(_tools())
    assert "== scene.inspect ==" in out
    assert "Params: path*:string depth:integer=3" in out
    assert "[WRITE]" in out


def test_s6_help_matches_schema_registry() -> None:
    """Generated help format matches SchemaRegistry.format_text()."""
    tools = _tools()
    schema_out = gen_schema_init(tools)

    registry = SchemaRegistry()
    ns: dict = {}
    exec(schema_out, ns)  # noqa: S102
    ns["init"](registry)

    reg_text = registry.format_text(["scene.inspect"])
    help_text = gen_help_text(tools)

    help_inspect = help_text.split("\n\n")[0]
    assert "== scene.inspect ==" in reg_text
    assert "== scene.inspect ==" in help_inspect
    assert "path*:string" in reg_text
    assert "path*:string" in help_inspect
    assert "depth:integer" in reg_text
    assert "depth:integer" in help_inspect


def test_escape_quotes_in_summary() -> None:
    src = """TOOL a.b "Use 'inspect' mode" read\nEND"""
    tools = parse_tools(src)
    out = gen_descriptors(tools)
    assert "\\'inspect\\'" not in out  # single quotes don't need escape
    assert "Use 'inspect' mode" in out


def test_idempotent_write_roundtrip() -> None:
    src = 'TOOL cache.clear "Clear cache" idempotent_write BATCHABLE\nEND'
    tools = parse_tools(src)
    desc = gen_descriptors(tools)
    assert "CommandEffect.IDEMPOTENT_WRITE" in desc
    help_out = gen_help_text(tools)
    assert "[IDEMPOTENT_WRITE]" in help_out


def test_escape_double_quotes_in_summary() -> None:
    src = 'TOOL a.b "Say \\"hello\\"" read\nEND'
    tools = parse_tools(src)
    desc = gen_descriptors(tools)
    assert 'Say "hello"' in desc
    compiled = compile(desc, "<test>", "exec")
    assert compiled is not None


def test_client_stubs_py_signature() -> None:
    out = gen_client_stubs_py(_tools())
    assert "async def scene_inspect(" in out
    assert "path: str" in out
    assert "depth: int = 3" in out
    assert "-> CommandResult" in out
    assert '"""Inspect scene hierarchy."""' in out


def test_client_stubs_py_compilable() -> None:
    code = gen_client_stubs_py(_tools())
    compiled = compile(code, "<stubs>", "exec")
    assert compiled is not None


def test_client_stubs_py_write_effect() -> None:
    out = gen_client_stubs_py(_tools())
    assert "async def scene_set_active(" in out
    assert "active: bool" in out


def test_client_stubs_ts_signature() -> None:
    out = gen_client_stubs_ts(_tools())
    assert "scene_inspect(" in out
    assert "path: string" in out
    assert "depth?: number" in out
    assert "Promise<CommandResult>" in out
    assert "/** Inspect scene hierarchy. */" in out


def test_client_stubs_ts_write_tool() -> None:
    out = gen_client_stubs_ts(_tools())
    assert "scene_set_active(" in out
    assert "active: boolean" in out


def test_descriptors_importable(tmp_path) -> None:
    """Generated descriptor file is valid Python."""
    tools = _tools()
    code = gen_descriptors(tools)
    f = tmp_path / "tool_descriptors.py"
    f.write_text(code, encoding="utf-8")
    compiled = compile(code, str(f), "exec")
    assert compiled is not None


def test_descriptor_defaults_preserve_validated_types() -> None:
    src = r'''
TOOL preferences "Configure preferences" write
  PARAM label str DEFAULT "A \"quoted\" value" "Label"
  PARAM empty str DEFAULT "" "Empty label"
  PARAM depth int DEFAULT 003 "Depth"
  PARAM ratio float DEFAULT 3 "Ratio"
  PARAM enabled bool DEFAULT YES "Enabled"
END
'''
    tools = parse_tools(src)
    namespace: dict = {}
    exec(gen_descriptors(tools), namespace)  # noqa: S102
    params = namespace["PREFERENCES"].params
    defaults = [(type(param.default), param.default) for param in params]
    assert defaults == [
        (str, 'A "quoted" value'),
        (str, ""),
        (int, 3),
        (float, 3.0),
        (bool, True),
    ]
    assert "empty:string=" in gen_help_text(tools)


def test_schema_init_callable(tmp_path) -> None:
    """Generated schema init can be exec'd with a registry."""
    tools = _tools()
    code = gen_schema_init(tools)
    ns: dict = {}
    exec(code, ns)  # noqa: S102
    registry = SchemaRegistry()
    ns["init"](registry)
    assert registry.get_full("scene.inspect") is not None
    assert registry.get_full("scene.set_active") is not None


# --- gen_batch_examples tests ---

_MULTI_NS_SRC = """\
TOOL scene.inspect "Inspect scene hierarchy" read BATCHABLE
  PARAM path REQUIRED str "object path filter"
  PARAM depth int DEFAULT 3 "max tree depth"
END

TOOL scene.create "Create object" write BLAST 2
  PARAM name REQUIRED str "object name"
  PARAM parent str "parent path"
END

TOOL anim.play "Play animation" read
  PARAM clip REQUIRED str "clip name"
END
"""


def test_batch_examples_contains_ref_syntax() -> None:
    tools = parse_tools(_MULTI_NS_SRC)
    out = gen_batch_examples(tools)
    assert "$" in out, "output must contain $ref variable binding syntax"


def test_batch_examples_groups_by_namespace() -> None:
    tools = parse_tools(_MULTI_NS_SRC)
    out = gen_batch_examples(tools)
    assert "scene.inspect" in out
    assert "scene.create" in out
    assert "anim.play" in out


def test_batch_examples_compact() -> None:
    tools = parse_tools(_MULTI_NS_SRC)
    out = gen_batch_examples(tools)
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    assert len(lines) < 30, f"output too long: {len(lines)} non-blank lines"
