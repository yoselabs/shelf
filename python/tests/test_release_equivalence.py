from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.test_release_check import commit, git, hermetic_git, write
from tools.changelog import changelog
from tools.release_blueprint import release_blueprint as rb
from tools.release_blueprint import version_only
from tools.tag_check import tag_check
from tools.tag_package import tag_package

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["hermetic_git"]

MANIFEST = """[project]
name = "blueprint"
version = "1.0.0"
dependencies = ["child[fast]>=1.0.0,<2", "other>=1.0.0,<2"]
[project.optional-dependencies]
extra = ["child>=1.0.0,<2"]
"""
LOCK = """version = 1
[[package]]
name = "blueprint"
version = "1.0.0"
source = { editable = "packages/blueprint" }
[package.metadata]
requires-dist = [
    { name = "child", specifier = ">=1.0.0,<2" },
    { name = "other", specifier = ">=1.0.0,<2" },
]
[[package]]
name = "child"
version = "1.0.0"
source = { editable = "packages/child" }
[[package]]
name = "third-party"
version = "1.0.0"
source = { registry = "https://example.invalid" }
wheels = [{ hash = "sha256:old" }]
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    work = tmp_path / "shelf"
    work.mkdir()
    git(work, "init", "-q", "--initial-branch=main")
    write(work, "packages/blueprint/pyproject.toml", MANIFEST)
    for name in ("child", "other"):
        write(work, f"packages/{name}/pyproject.toml", f'[project]\nname="{name}"\nversion="1.0.0"\n')
    write(work, "packages/blueprint/src/blueprint/shelf_sources.toml", "")
    write(work, "packages/blueprint/src/blueprint/tool_versions.toml", 'ruff = "1.0.0"\n')
    write(work, rb.CATALOG_ENTRY, 'name="blueprint"\nrelease="blueprint-v1.0.0"\n')
    write(work, "catalog/child.toml", 'name="child"\nrelease="child-v1.0.0"\n')
    write(work, "catalog/README.md", "| blueprint | blueprint-v1.0.0 |\n| child | child-v1.0.0 |\n| other | other-v1.0.0 |\n")
    write(work, "packages/blueprint/CHANGELOG.md", "# Changelog\n")
    write(work, "uv.lock", LOCK)
    write(work, "code.py", "x = 1\n")
    write(work, ".gitignore", ".blueprint-replay/\n")
    rb.emit_inventory(work)
    commit(work, "trialled")
    return work


def bump(repo: Path) -> None:
    for path in ("packages/blueprint/pyproject.toml", "packages/child/pyproject.toml"):
        text = (repo / path).read_text(encoding="utf-8")
        write(repo, path, text.replace('version = "1.0.0"', 'version = "1.1.0"').replace('version="1.0.0"', 'version="1.1.0"'))


@pytest.mark.parametrize("kind", ["version", "floor", "optional-floor", "catalog", "readme", "notes", "lock", "inventory"])
def test_only_release_metadata_can_reuse_a_trial(repo: Path, kind: str) -> None:
    before = git(repo, "rev-parse", "HEAD")
    bump(repo)
    if kind in {"floor", "optional-floor"}:
        needle = "child[fast]>=1.0.0" if kind == "floor" else "child>=1.0.0"
        write(
            repo,
            "packages/blueprint/pyproject.toml",
            (rb.blueprint_file(repo, rb.PYPROJECT)).read_text().replace(needle, needle.replace("1.0.0", "1.1.0")),
        )
    if kind == "catalog":
        write(repo, rb.CATALOG_ENTRY, 'name="blueprint"\nrelease="blueprint-v1.1.0"\n')
    if kind == "readme":
        write(repo, "catalog/README.md", (repo / "catalog/README.md").read_text().replace("blueprint-v1.0.0", "blueprint-v1.1.0"))
    if kind == "notes":
        write(repo, "packages/blueprint/CHANGELOG.md", "## 1.1.0\n\nAnything in release notes.\n")
    if kind == "lock":
        changed = LOCK.replace('version = "1.0.0"', 'version = "1.1.0"', 2)
        write(repo, "uv.lock", changed.replace('name = "child", specifier = ">=1.0.0', 'name = "child", specifier = ">=1.1.0'))
    if kind == "inventory":
        rb.emit_inventory(repo)
    commit(repo, kind)
    assert version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) is None


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("code.py", "x = 2\n"),
        ("added.py", "x = 1\n"),
        ("packages/blueprint/changes/new.md", "- pending note\n"),
        ("packages/blueprint/src/blueprint/tool_versions.toml", 'ruff = "1.1.0"\n'),
        ("packages/blueprint/src/blueprint/shelf_sources.toml", '[renamed]\na="b"\n'),
        ("uv.lock", LOCK.replace('name = "third-party"\nversion = "1.0.0"', 'name = "third-party"\nversion = "1.1.0"')),
        ("uv.lock", LOCK.replace("sha256:old", "sha256:new")),
        ("uv.lock", LOCK.replace("https://example.invalid", "https://other.invalid")),
        ("uv.lock", LOCK + '\n[[package]]\nname="added"\nversion="1.0.0"\n'),
        ("uv.lock", LOCK.replace('name = "child"\nversion = "1.0.0"', 'name = "child"\nversion = "1.2.0"')),
        ("uv.lock", LOCK.replace('name = "other", specifier = ">=1.0.0', 'name = "other", specifier = ">=1.1.0')),
        ("uv.lock", LOCK.replace("version = 1", "version = 2")),
        ("packages/blueprint/pyproject.toml", MANIFEST.replace("other>=1.0.0", "other>=1.1.0")),
        ("packages/blueprint/pyproject.toml", MANIFEST.replace("child[fast]>=1.0.0", "child[fast]>=1.2.0")),
        ("packages/blueprint/pyproject.toml", MANIFEST.replace(">=1.0.0,<2", ">=1.1.0,<3")),
        (rb.CATALOG_ENTRY, 'name="blueprint"\nrelease="blueprint-v1.2.0"\n'),
        ("catalog/README.md", "| other | other-v1.1.0 |\n"),
        ("catalog/README.md", "| blueprint | blueprint-v1.0.0 |\r\n| child | child-v1.0.0 |\r\n| other | other-v1.0.0 |\r\n"),
        ("packages/blueprint/src/blueprint/data/release_inventory.json", "{}\n"),
        ("tests/new.py", "x = 2\n"),
        ("tools/new.py", "x = 2\n"),
        ("justfile", "check:\n  true\n"),
    ],
)
def test_real_or_uncertain_changes_refuse_reuse(repo: Path, path: str, text: str) -> None:
    before = git(repo, "rev-parse", "HEAD")
    bump(repo)
    write(repo, path, text)
    commit(repo, "real change")
    assert path in (version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) or "")


@pytest.mark.parametrize("kind", ["mode", "delete", "rename", "add-notes"])
def test_every_allowed_path_must_be_an_existing_regular_file_with_the_same_mode(repo: Path, kind: str) -> None:
    before = git(repo, "rev-parse", "HEAD")
    if kind == "mode":
        (rb.blueprint_file(repo, rb.CHANGELOG)).chmod(0o755)
    elif kind == "delete":
        (rb.blueprint_file(repo, rb.CHANGELOG)).unlink()
    elif kind == "rename":
        (rb.blueprint_file(repo, rb.CHANGELOG)).rename(repo / "packages/blueprint/OLD.md")
    else:
        write(repo, "packages/child/CHANGELOG.md", "notes\n")
    commit(repo, kind)
    assert version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) is not None


def test_collecting_fragments_still_requires_the_full_check_all(repo: Path) -> None:
    write(repo, "packages/blueprint/changes/pending.md", "- pending note\n")
    commit(repo, "pending note")
    before = git(repo, "rev-parse", "HEAD")
    changelog.collect(repo / "packages/blueprint", "1.1.0")
    commit(repo, "collect notes")
    assert version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) is not None


def test_a_catalog_version_on_another_packages_line_is_not_normalized(repo: Path) -> None:
    before = git(repo, "rev-parse", "HEAD")
    bump(repo)
    write(repo, "catalog/README.md", (repo / "catalog/README.md").read_text().replace("other-v1.0.0", "other-v1.1.0"))
    commit(repo, "wrong row")
    assert "catalog/README.md" in (version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) or "")


def test_stale_inventory_cannot_be_reused_even_if_valid_json(repo: Path) -> None:
    before = git(repo, "rev-parse", "HEAD")
    stale = (rb.blueprint_file(repo, rb.INVENTORY)).read_text()
    bump(repo)
    write(repo, "packages/blueprint/src/blueprint/data/release_inventory.json", stale + "\n")
    commit(repo, "stale inventory")
    assert "packages/blueprint/src/blueprint/data/release_inventory.json" in (
        version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) or ""
    )


def test_release_history_survives_moving_the_workspace(repo: Path) -> None:
    old = git(repo, "rev-parse", "HEAD")
    (repo / "packages").rename(repo / "python")
    manifest = repo / "pyproject.toml"
    write(repo, "python/pyproject.toml", manifest.read_text().replace("packages/*", "*"))
    manifest.unlink()
    (repo / "uv.lock").rename(repo / "python/uv.lock")
    lock = repo / "python/uv.lock"
    lock.write_text(lock.read_text().replace("packages/", ""))
    rb.emit_inventory(repo)
    commit(repo, "move workspace")
    before = git(repo, "rev-parse", "HEAD")
    for name in ("blueprint", "child"):
        path = f"python/{name}/pyproject.toml"
        text = (repo / path).read_text()
        write(repo, path, text.replace('version = "1.0.0"', 'version = "1.1.0"').replace('version="1.0.0"', 'version="1.1.0"'))
    lock.write_text(lock.read_text().replace('version = "1.0.0"', 'version = "1.1.0"', 2))
    rb.emit_inventory(repo)
    commit(repo, "release in moved workspace")
    after = git(repo, "rev-parse", "HEAD")

    assert version_only.reason(repo / "python", before, after) is None
    assert tag_check.versions_at(repo / "python", [(old, "blueprint"), (after, "blueprint")]) == {
        (old, "blueprint"): "1.0.0",
        (after, "blueprint"): "1.1.0",
    }
    assert tag_package.introducing_commit(repo / "python", after, "blueprint", "1.0.0") == old
