"""The release script: the blueprint version files bumped together, and no tag without the version commit."""

import subprocess
import sys
from pathlib import Path

import pytest

from tools.release_blueprint import release_blueprint as rb

PYPROJECT = '[project]\nname = "blueprint"\nversion = "0.26.0"\n'
CATALOG = 'name = "blueprint"\nrelease = "blueprint-v0.26.0"\ncapability = "x"\n'
CHANGELOG = "# Changelog\n\n## Unreleased\n\n- a change\n\n## 0.26.0\n\n- older\n"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True, text=True
    )
    return done.stdout


def fake_repo(tmp_path: Path, changelog: str = CHANGELOG) -> Path:
    repo = tmp_path / "shelf"
    (repo / "packages" / "blueprint").mkdir(parents=True)
    (repo / "catalog").mkdir()
    (repo / "packages" / "blueprint" / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (repo / "packages" / "blueprint" / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    (repo / "catalog" / "blueprint.toml").write_text(CATALOG, encoding="utf-8")
    git(repo.parent, "init", "-q", "-b", "main", str(repo))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def test_bump_edits_the_three_files_then_runs_the_lock_and_the_projection(tmp_path: Path):
    repo = fake_repo(tmp_path)
    ran: list[list[str]] = []
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: ran.append(argv))
    assert 'version = "0.26.1"' in (repo / "packages/blueprint/pyproject.toml").read_text(encoding="utf-8")
    assert 'release = "blueprint-v0.26.1"' in (repo / "catalog/blueprint.toml").read_text(encoding="utf-8")
    log = (repo / "packages/blueprint/CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.26.1\n\n- a change" in log
    assert "## Unreleased" not in log
    assert ["uv", "lock"] in ran
    assert ["uv", "run", "python", "tools/catalog/catalog.py"] in ran
    assert ran.index(["uv", "lock"]) > -1


def test_bump_adds_a_heading_when_the_changelog_has_no_unreleased(tmp_path: Path):
    repo = fake_repo(tmp_path, "# Changelog\n\n## 0.26.0\n\n- older\n")
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    assert (repo / "packages/blueprint/CHANGELOG.md").read_text(encoding="utf-8").startswith("# Changelog\n\n## 0.26.1\n\n## 0.26.0")


@pytest.mark.parametrize("version", ["0.26.0", "0.25.9", "1.0", "x"])
def test_bump_refuses_a_version_that_is_not_newer_or_not_semver(tmp_path: Path, version: str):
    repo = fake_repo(tmp_path)
    with pytest.raises(SystemExit):
        rb.bump(repo, version, run=lambda argv, cwd: None)
    assert (repo / "packages/blueprint/pyproject.toml").read_text(encoding="utf-8") == PYPROJECT


def test_tag_refuses_while_the_version_is_not_committed(tmp_path: Path):
    repo = fake_repo(tmp_path)
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)  # edited, not committed
    with pytest.raises(SystemExit, match="commit"):
        rb.tag(repo, "0.26.1")
    assert git(repo, "tag", "--list") == ""


def test_tag_refuses_when_head_declares_another_version(tmp_path: Path):
    repo = fake_repo(tmp_path)
    with pytest.raises(SystemExit, match=r"0\.26\.0"):
        rb.tag(repo, "0.26.1")


def test_tag_cuts_an_annotated_tag_on_a_committed_version(tmp_path: Path):
    repo = fake_repo(tmp_path)
    rb.bump(repo, "0.26.1", run=lambda argv, cwd: None)
    git(repo, "commit", "-qam", "bump")
    rb.tag(repo, "0.26.1")
    assert git(repo, "tag", "--list").split() == ["blueprint-v0.26.1"]
    assert git(repo, "cat-file", "-t", "blueprint-v0.26.1").strip() == "tag"


def test_help_exits_zero_and_prints_usage():
    done = subprocess.run(
        [sys.executable, "-I", "tools/release_blueprint/release_blueprint.py", "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "usage" in done.stdout
