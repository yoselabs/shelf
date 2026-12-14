"""Packaged inventory must parse and record the declared Blueprint version.

Every other manifest fact can legitimately change between releases, regardless of
the changelog heading. Full freshness belongs to emit/tag at the release boundary.
The version check catches a bump that forgot to emit without blocking ordinary work.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from blueprint.release_inventory import Inventory, build_inventory

from tools.release_blueprint import release_blueprint as rb

ROOT = Path(__file__).resolve().parents[1]


def assert_release_inventory(repo: Path) -> None:
    stored = Inventory.from_json((repo / rb.INVENTORY).read_text(encoding="utf-8"))
    assert next(row.version for row in stored.packages if row.name == "blueprint") == rb.declared(
        (repo / rb.PYPROJECT).read_text(encoding="utf-8")
    ), "release inventory has a stale Blueprint version"


def test_repository_manifest_inventory_round_trips() -> None:
    current = build_inventory(
        {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in ROOT.glob("packages/*/pyproject.toml")},
        {},
        removal_map=(ROOT / rb.POLICY).read_text(encoding="utf-8"),
    )
    assert Inventory.from_json(current.to_json()) == current


def test_packaged_release_inventory_is_current() -> None:
    assert_release_inventory(ROOT)


@pytest.mark.slow(budget=60, reason="build the release wheel to verify Hatch includes the manifest inventory")
def test_release_inventory_ships_in_the_wheel(tmp_path: Path) -> None:
    package = tmp_path / "blueprint"
    shutil.copytree(ROOT / "packages/blueprint", package)
    destination = tmp_path / "dist"
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(destination), str(package)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    (wheel,) = destination.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        assert archive.read("blueprint/data/release_inventory.json") == (ROOT / rb.INVENTORY).read_bytes()


@pytest.mark.parametrize("released", [False, True])
@pytest.mark.parametrize("edit", ["dependency", "version"])
def test_only_blueprint_version_changes_require_emission(tmp_path: Path, edit: str, *, released: bool) -> None:
    manifest = tmp_path / rb.PYPROJECT
    manifest.parent.mkdir(parents=True)
    manifest.write_text('[project]\nname="blueprint"\nversion="1.0.0"\n', encoding="utf-8")
    policy = tmp_path / rb.POLICY
    policy.parent.mkdir(parents=True)
    policy.write_text("", encoding="utf-8")
    (tmp_path / rb.CHANGELOG).write_text("## 1.0.0\n" if released else "## Unreleased\n", encoding="utf-8")
    rb.emit_inventory(tmp_path)
    original = manifest.read_text(encoding="utf-8")
    manifest.write_text(
        original + 'dependencies=["new"]\n' if edit == "dependency" else original.replace("1.0.0", "1.0.1"), encoding="utf-8"
    )
    if edit == "version":
        with pytest.raises(AssertionError, match="stale"):
            assert_release_inventory(tmp_path)
    else:
        assert_release_inventory(tmp_path)
    rb.emit_inventory(tmp_path)
    first = (tmp_path / rb.INVENTORY).read_bytes()
    rb.emit_inventory(tmp_path)
    assert (tmp_path / rb.INVENTORY).read_bytes() == first
    assert_release_inventory(tmp_path)
