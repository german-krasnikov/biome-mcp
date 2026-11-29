"""S3-S6: CommandEffect, ParamSpec, CommandDescriptor."""

import pytest

from biome_mcp.models.descriptor import CommandDescriptor, CommandEffect, ParamSpec


def test_command_effect_enum_values():
    assert CommandEffect.READ == "read"
    assert CommandEffect.WRITE == "write"
    assert CommandEffect.IDEMPOTENT_WRITE == "idempotent_write"


def test_param_spec_required_defaults():
    p = ParamSpec(name="path", param_type=str)
    assert p.required is True
    assert p.default is None


def test_descriptor_is_frozen():
    d = CommandDescriptor(
        name="scene.inspect", namespace="scene", summary="Inspect scene",
        params=(),
    )
    with pytest.raises(AttributeError):
        d.name = "other"  # type: ignore[misc]


def test_descriptor_batchable_default_true():
    d = CommandDescriptor(
        name="scene.inspect", namespace="scene", summary="Inspect",
        params=(),
    )
    assert d.batchable is True
    assert d.effect is CommandEffect.READ
    assert d.requires == frozenset()


def test_descriptor_blast_radius_default_zero():
    d = CommandDescriptor(
        name="scene.inspect", namespace="scene", summary="Inspect",
        params=(),
    )
    assert d.blast_radius == 0


def test_descriptor_blast_radius_explicit():
    d = CommandDescriptor(
        name="scene.delete_all", namespace="scene", summary="Delete all",
        params=(), blast_radius=5,
    )
    assert d.blast_radius == 5


def test_descriptor_timeout_ms_default():
    d = CommandDescriptor(
        name="scene.inspect", namespace="scene", summary="Inspect",
        params=(),
    )
    assert d.timeout_ms == 30_000


def test_descriptor_custom_timeout():
    d = CommandDescriptor(
        name="scene.inspect", namespace="scene", summary="Inspect",
        params=(), timeout_ms=5000,
    )
    assert d.timeout_ms == 5000
