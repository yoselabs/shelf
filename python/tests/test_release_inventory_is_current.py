from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from blueprint.release_inventory import Inventory, build_inventory
from gate_runner_python.graph import member_paths, package_path, repository

from tools.release_blueprint import release_blueprint as rb

ROOT = Path(__file__).resolve().parents[1]


def assert_release_inventory(repo: Path) -> None:
    stored = Inventory.from_json((rb.blueprint_file(repo, rb.INVENTORY)).read_text(encoding="utf-8"))
    assert next(row.version for row in stored.packages if row.name == "blueprint") == rb.declared(
        (rb.blueprint_file(repo, rb.PYPROJECT)).read_text(encoding="utf-8")
    ), "release inventory has a stale Blueprint version"


def test_repository_manifest_inventory_round_trips() -> None:
    repo = repository(ROOT)
    current = build_inventory(
        {
            f"{directory}/pyproject.toml": (repo / directory / "pyproject.toml").read_text(encoding="utf-8")
            for directory in member_paths(repo).values()
        },
        {},
        removal_map=(rb.blueprint_file(ROOT, rb.POLICY)).read_text(encoding="utf-8"),
    )
    assert Inventory.from_json(current.to_json()) == current


def test_packaged_release_inventory_is_current() -> None:
    assert_release_inventory(ROOT)


def test_release_inventory_ships_in_the_wheel(tmp_path: Path) -> None:
    package = tmp_path / "blueprint"
    shutil.copytree(package_path(ROOT, "blueprint"), package)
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
        assert archive.read("blueprint/data/release_inventory.json") == (rb.blueprint_file(ROOT, rb.INVENTORY)).read_bytes()
        assert not any(name.startswith("changes/") or "/changes/" in name or name.endswith("CHANGELOG.md") for name in archive.namelist())


@pytest.mark.parametrize("released", [False, True])
@pytest.mark.parametrize("edit", ["dependency", "version"])
def test_only_blueprint_version_changes_require_emission(tmp_path: Path, edit: str, *, released: bool) -> None:
    manifest = tmp_path / "packages/blueprint/pyproject.toml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('[project]\nname="blueprint"\nversion="1.0.0"\n', encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*"]\n')
    policy = tmp_path / "packages/blueprint/src/blueprint/shelf_sources.toml"
    policy.parent.mkdir(parents=True)
    policy.write_text("", encoding="utf-8")
    (rb.blueprint_file(tmp_path, rb.CHANGELOG)).write_text("## 1.0.0\n" if released else "# Changelog\n", encoding="utf-8")
    if not released:
        changes = rb.blueprint_file(tmp_path, "changes")
        changes.mkdir()
        (changes / "pending.md").write_text("- pending change\n", encoding="utf-8")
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
    first = (rb.blueprint_file(tmp_path, rb.INVENTORY)).read_bytes()
    rb.emit_inventory(tmp_path)
    assert (rb.blueprint_file(tmp_path, rb.INVENTORY)).read_bytes() == first
    assert_release_inventory(tmp_path)
