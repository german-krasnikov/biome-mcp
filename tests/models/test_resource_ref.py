"""Tests for ResourceRef model and its integration with CommandResult."""

from biome_mcp.models.resource_ref import ResourceRef
from biome_mcp.models.result import CommandResult, CommandStatus


def test_resource_ref_creation():
    ref = ResourceRef(uri="unity://scene/Main", name="Main Scene", mime_type="application/json")
    assert ref.uri == "unity://scene/Main"
    assert ref.name == "Main Scene"
    assert ref.mime_type == "application/json"


def test_resource_ref_defaults():
    ref = ResourceRef(uri="unity://asset/tex.png")
    assert ref.name == ""
    assert ref.mime_type == ""


def test_resource_ref_frozen():
    ref = ResourceRef(uri="unity://scene/Main")
    try:
        ref.uri = "other"  # type: ignore[misc]
        raise AssertionError("Should raise")
    except AttributeError:
        pass


def test_command_result_default_no_links():
    r = CommandResult.ok("done")
    assert r.resource_links == ()


def test_command_result_with_resource_links():
    refs = (
        ResourceRef(uri="unity://scene/Main", name="Main"),
        ResourceRef(uri="unity://asset/tex.png", mime_type="image/png"),
    )
    r = CommandResult(
        status=CommandStatus.OK,
        text="found 2 resources",
        resource_links=refs,
    )
    assert len(r.resource_links) == 2
    assert r.resource_links[0].uri == "unity://scene/Main"
    assert r.resource_links[1].mime_type == "image/png"
