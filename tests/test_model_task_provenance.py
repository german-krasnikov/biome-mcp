import json
from types import SimpleNamespace

import pytest

from tests import model_task_provenance as provenance

REF = "1" * 40


def test_attests_installed_commit_and_checks_import_ownership(tmp_path, monkeypatch):
    relative = "biome_mcp/__init__.py"
    module = tmp_path / relative
    module.parent.mkdir()
    module.touch()
    metadata = {
        "url": "https://github.com/german-krasnikov/biome-mcp.git",
        "vcs_info": {"vcs": "git", "requested_revision": "a-branch", "commit_id": REF},
    }
    dist = SimpleNamespace(
        version="0.1.0", files=[relative], locate_file=lambda name: tmp_path / name,
        read_text=lambda name: json.dumps(metadata),
    )
    monkeypatch.setattr(provenance, "distribution", lambda name: dist)
    spec = SimpleNamespace(origin=str(module))
    monkeypatch.setattr(provenance, "find_spec", lambda name: spec)
    assert provenance.installed_commit("biome-mcp", "biome_mcp", "biome-mcp", REF)["commit"] == REF
    with pytest.raises(RuntimeError, match="expected"):
        provenance.installed_commit("biome-mcp", "biome_mcp", "biome-mcp", "2" * 40)
    spec.origin = str(tmp_path / "shadow.py")
    with pytest.raises(RuntimeError, match="not owned"):
        provenance.installed_commit("biome-mcp", "biome_mcp", "biome-mcp", REF)


def test_user_provided_revision_is_not_evidence(tmp_path, monkeypatch):
    module = tmp_path / "adapter.py"
    dist = SimpleNamespace(
        files=["adapter.py"], locate_file=lambda name: tmp_path / name,
        read_text=lambda name: json.dumps({
            "url": "https://github.com/german-krasnikov/biome-libgdx-mcp.git",
            "vcs_info": {"vcs": "git", "requested_revision": REF},
        }),
    )
    monkeypatch.setattr(provenance, "distribution", lambda name: dist)
    monkeypatch.setattr(provenance, "find_spec", lambda name: SimpleNamespace(origin=str(module)))
    with pytest.raises(RuntimeError, match="Git install metadata"):
        provenance.installed_commit("biome-libgdx-mcp", "adapter", "biome-libgdx-mcp", REF)
