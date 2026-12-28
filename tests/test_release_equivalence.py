from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.test_release_check import commit, git, hermetic_git, write
from tools.release_blueprint import release_blueprint as rb
from tools.release_blueprint import version_only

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
    write(work, rb.PYPROJECT, MANIFEST)
    for name in ("child", "other"):
        write(work, f"packages/{name}/pyproject.toml", f'[project]\nname="{name}"\nversion="1.0.0"\n')
    write(work, rb.POLICY, "")
    write(work, rb.TOOL_VERSIONS, 'ruff = "1.0.0"\n')
    write(work, rb.CATALOG_ENTRY, 'name="blueprint"\nrelease="blueprint-v1.0.0"\n')
    write(work, "catalog/child.toml", 'name="child"\nrelease="child-v1.0.0"\n')
    write(work, "catalog/README.md", "| blueprint | blueprint-v1.0.0 |\n| child | child-v1.0.0 |\n| other | other-v1.0.0 |\n")
    write(work, rb.CHANGELOG, "## Unreleased\n")
    write(work, "uv.lock", LOCK)
    write(work, "code.py", "x = 1\n")
    write(work, ".gitignore", ".blueprint-replay/\n")
    rb.emit_inventory(work)
    commit(work, "trialled")
    return work


def bump(repo: Path) -> None:
    for path in (rb.PYPROJECT, "packages/child/pyproject.toml"):
        text = (repo / path).read_text(encoding="utf-8")
        write(repo, path, text.replace('version = "1.0.0"', 'version = "1.1.0"').replace('version="1.0.0"', 'version="1.1.0"'))


@pytest.mark.parametrize("kind", ["version", "floor", "optional-floor", "catalog", "readme", "notes", "lock", "inventory"])
def test_only_release_metadata_can_reuse_a_trial(repo: Path, kind: str) -> None:
    before = git(repo, "rev-parse", "HEAD")
    bump(repo)
    if kind in {"floor", "optional-floor"}:
        needle = "child[fast]>=1.0.0" if kind == "floor" else "child>=1.0.0"
        write(repo, rb.PYPROJECT, (repo / rb.PYPROJECT).read_text().replace(needle, needle.replace("1.0.0", "1.1.0")))
    if kind == "catalog":
        write(repo, rb.CATALOG_ENTRY, 'name="blueprint"\nrelease="blueprint-v1.1.0"\n')
    if kind == "readme":
        write(repo, "catalog/README.md", (repo / "catalog/README.md").read_text().replace("blueprint-v1.0.0", "blueprint-v1.1.0"))
    if kind == "notes":
        write(repo, rb.CHANGELOG, "## 1.1.0\n\nAnything in release notes.\n")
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
        (rb.TOOL_VERSIONS, 'ruff = "1.1.0"\n'),
        (rb.POLICY, '[renamed]\na="b"\n'),
        ("uv.lock", LOCK.replace('name = "third-party"\nversion = "1.0.0"', 'name = "third-party"\nversion = "1.1.0"')),
        ("uv.lock", LOCK.replace("sha256:old", "sha256:new")),
        ("uv.lock", LOCK.replace("https://example.invalid", "https://other.invalid")),
        ("uv.lock", LOCK + '\n[[package]]\nname="added"\nversion="1.0.0"\n'),
        ("uv.lock", LOCK.replace('name = "child"\nversion = "1.0.0"', 'name = "child"\nversion = "1.2.0"')),
        ("uv.lock", LOCK.replace('name = "other", specifier = ">=1.0.0', 'name = "other", specifier = ">=1.1.0')),
        ("uv.lock", LOCK.replace("version = 1", "version = 2")),
        (rb.PYPROJECT, MANIFEST.replace("other>=1.0.0", "other>=1.1.0")),
        (rb.PYPROJECT, MANIFEST.replace("child[fast]>=1.0.0", "child[fast]>=1.2.0")),
        (rb.PYPROJECT, MANIFEST.replace(">=1.0.0,<2", ">=1.1.0,<3")),
        (rb.CATALOG_ENTRY, 'name="blueprint"\nrelease="blueprint-v1.2.0"\n'),
        ("catalog/README.md", "| other | other-v1.1.0 |\n"),
        ("catalog/README.md", "| blueprint | blueprint-v1.0.0 |\r\n| child | child-v1.0.0 |\r\n| other | other-v1.0.0 |\r\n"),
        (rb.INVENTORY, "{}\n"),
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
        (repo / rb.CHANGELOG).chmod(0o755)
    elif kind == "delete":
        (repo / rb.CHANGELOG).unlink()
    elif kind == "rename":
        (repo / rb.CHANGELOG).rename(repo / "packages/blueprint/OLD.md")
    else:
        write(repo, "packages/child/CHANGELOG.md", "notes\n")
    commit(repo, kind)
    assert version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) is not None


def test_a_catalog_version_on_another_packages_line_is_not_normalized(repo: Path) -> None:
    before = git(repo, "rev-parse", "HEAD")
    bump(repo)
    write(repo, "catalog/README.md", (repo / "catalog/README.md").read_text().replace("other-v1.0.0", "other-v1.1.0"))
    commit(repo, "wrong row")
    assert "catalog/README.md" in (version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) or "")


def test_stale_inventory_cannot_be_reused_even_if_valid_json(repo: Path) -> None:
    before = git(repo, "rev-parse", "HEAD")
    stale = (repo / rb.INVENTORY).read_text()
    bump(repo)
    write(repo, rb.INVENTORY, stale + "\n")
    commit(repo, "stale inventory")
    assert rb.INVENTORY in (version_only.reason(repo, before, git(repo, "rev-parse", "HEAD")) or "")
