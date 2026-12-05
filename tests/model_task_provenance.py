"""Attest import provenance for the final native libGDX benchmark."""

import json
import re
import subprocess
from importlib.metadata import distribution
from importlib.util import find_spec
from pathlib import Path


def installed_commit(package, module, repository, expected):
    """Check PEP 610 commit_id and ensure the import belongs to that distribution."""
    if not re.fullmatch(r"[a-f0-9]{40}", expected):
        raise RuntimeError(f"{package}: expected a full 40-character commit SHA")
    dist = distribution(package)
    direct = json.loads(dist.read_text("direct_url.json") or "{}")
    vcs = direct.get("vcs_info", {})
    commit = vcs.get("commit_id")
    url = direct.get("url")
    if (
        url not in {
            f"https://github.com/german-krasnikov/{repository}",
            f"https://github.com/german-krasnikov/{repository}.git",
        }
        or vcs.get("vcs") != "git"
        or not isinstance(commit, str)
        or not re.fullmatch(r"[a-f0-9]{40}", commit)
    ):
        raise RuntimeError(f"{package}: missing verified Git install metadata for {repository}")
    if commit != expected:
        raise RuntimeError(f"{package}: installed {commit}, expected {expected}")
    spec = find_spec(module)
    path = Path(spec.origin).resolve() if spec and spec.origin else None
    if not path or not any(
        path == Path(dist.locate_file(file)).resolve() for file in dist.files or ()
    ):
        raise RuntimeError(f"{module}: {path} is not owned by installed {package}")
    return {"commit": commit, "version": dist.version, "import_file": str(path), "url": url}


def installed_packages(framework_ref, adapter_ref, core_ref):
    return {
        "framework": installed_commit("biome-mcp", "biome_mcp", "biome-mcp", framework_ref),
        "core": installed_commit(
            "biome-editor-core", "biome_editor", "biome-game-engine-core-mcp", core_ref
        ),
        "adapter": installed_commit(
            "biome-libgdx-mcp", "libgdx_mcp", "biome-libgdx-mcp", adapter_ref
        ),
    }


def fixture_commit(checkout, expected):
    def git(*args):
        return subprocess.check_output(["git", "-C", checkout, *args], text=True).strip()

    head = git("rev-parse", "HEAD")
    if Path(git("rev-parse", "--show-toplevel")).resolve() != checkout:
        raise RuntimeError(f"Not the fixture repository root: {checkout}")
    if head != expected or git("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError(f"Fixture checkout is dirty or not at {expected}: {checkout} ({head})")
    return head
