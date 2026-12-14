"""Workspace membership, source provenance, and decision isolation in discovery."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import plan
from blueprint.model import Profile
from blueprint.runner import Run
from blueprint.shelf_discovery import discover

if TYPE_CHECKING:
    from pathlib import Path

URL = "https://github.com/yoselabs/shelf"
TARGET = "blueprint-v0.43.10"


@pytest.mark.parametrize(
    ("members", "exclude", "folder", "member"),
    [
        ('["packages/*"]', "[]", "independent", False),
        ('["packages/*"]', '["packages/excluded"]', "packages/excluded", False),
        ('["packages/*"]', "[]", "packages/nested/member", False),
        ('["packages/**"]', "[]", "packages/nested/member", True),
        ('["packages/**/lib?"]', "[]", "packages/nested/lib1", True),
        ('["packages/**/lib?"]', '["packages/**/lib[0-9]"]', "packages/nested/lib1", False),
        ('["packages/**/lib?"]', "[]", "packages/lib1", True),
    ],
)
def test_only_declared_members_inherit_workspace_sources(tmp_path: Path, members: str, exclude: str, folder: str, *, member: bool) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.uv.workspace]\nmembers = {members}\nexclude = {exclude}\n[tool.uv.sources]\nany-gate = {{workspace = true}}\n"
    )
    directory = tmp_path / folder
    directory.mkdir(parents=True)
    (directory / "pyproject.toml").write_text('[project]\ndependencies = ["any-gate"]')
    entries = discover(tmp_path, TARGET)
    excluded = exclude != "[]"
    assert len(entries) == (0 if member else 1 if excluded else 2)
    if entries:
        assert {entry.status for entry in entries} == ({"ready"} if excluded else {"blocked"})
        assert any("does not list" in entry.reason for entry in entries) is (not excluded)


@pytest.mark.parametrize("patterns", ['["../x"]', '["/absolute"]', '"packages/*"', "[123]"])
def test_invalid_workspace_globs_are_blockers(tmp_path: Path, patterns: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f"[tool.uv.workspace]\nmembers = {patterns}")
    run = Run(Profile("library", (), (), (), None), "green", (), ())
    proposal = plan.build(run, repo=tmp_path, target=TARGET)
    (entry,) = (entry for entry in proposal.entries if entry.file == "pyproject.toml")
    assert entry.status == "blocked"
    assert "workspace" in entry.reason
    assert patterns.strip("[]") in entry.reason or patterns.strip('[]"') in entry.reason
    assert entry.file == "pyproject.toml"


def test_nearest_workspace_cannot_be_bypassed_by_outer_membership(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["nested/**"]\n[tool.uv.sources]\nany-gate = {workspace = true}'
    )
    nested = tmp_path / "nested"
    member = nested / "member"
    member.mkdir(parents=True)
    (nested / "pyproject.toml").write_text("[tool.uv.workspace]\nmembers = []")
    (member / "pyproject.toml").write_text('[project]\ndependencies = ["any-gate"]')
    entries = discover(tmp_path, TARGET)
    assert any(entry.project == "nested/member" and "does not list" in entry.reason for entry in entries)
    assert all(entry.status == "blocked" for entry in entries)


def test_member_leftover_lock_does_not_split_snapshot_owner(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n[tool.uv.sources]\n'
        f'verbs = {{git = "{URL}", tag = "blueprint-v0.1.0", subdirectory = "packages/verbs"}}'
    )
    member = tmp_path / "packages/member"
    member.mkdir(parents=True)
    (member / "uv.lock").write_text("")
    (member / "pyproject.toml").write_text(
        f'[tool.uv.sources]\nany-agent = {{git = "{URL}", tag = "{TARGET}", subdirectory = "packages/any-agent"}}'
    )
    entries = discover(tmp_path, TARGET)
    assert entries
    assert {entry.decision_id for entry in entries} == {"./shelf-snapshot"}
    assert all(entry.status == "blocked" for entry in entries)


@pytest.mark.parametrize("declaration", ["table", "dotted", "inline"])
def test_equal_source_tables_keep_the_selected_keys_spelling(tmp_path: Path, declaration: str) -> None:
    first = "{workspace=true, editable=false}"
    second = "{ editable = false, workspace = true }"
    declarations = {
        "table": f"[tool.uv.sources]\nunrelated = {first}\nverbs = {second}",
        "dotted": f'tool.uv.sources.unrelated = {first}\ntool.uv.sources."verbs" = {second}',
        "inline": f"tool = {{ uv = {{ sources = {{ unrelated = {first}, verbs = {second} }} }} }}",
    }
    (tmp_path / "pyproject.toml").write_text(declarations[declaration])
    (entry,) = discover(tmp_path, TARGET)
    assert entry.selector == "tool.uv.sources.verbs"
    assert entry.before == second


def test_directory_named_like_a_decision_namespace_does_not_split_owner(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.uv.sources]\nverbs = {workspace = true, editable = false}")
    directory = tmp_path / "shelf-workspace-source"
    directory.mkdir()
    (directory / "pyproject.toml").write_text(f'[tool.uv.sources]\nverbs = {{git = "{URL}", tag = "old", subdirectory = "packages/verbs"}}')
    entries = discover(tmp_path, TARGET)
    assert len(entries) == 2
    blocker = next(entry for entry in entries if entry.status == "blocked")
    snapshot = next(entry for entry in entries if entry.status == "ready")
    assert blocker.decision_id.startswith("/")
    assert snapshot.decision_id == "./shelf-snapshot"


def test_renamed_source_with_new_subdirectory_emits_no_noop(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.uv.sources]\nany-gate = {{git = "{URL}", tag = "old", subdirectory = "packages/gate-runner"}}'
    )
    entries = discover(tmp_path, TARGET)
    assert entries
    assert all(entry.before != entry.after for entry in entries)
    assert all(entry.status == "ready" for entry in entries)


@pytest.mark.parametrize("shelf_use", [False, True])
def test_lockless_nonmember_fixture_cannot_block_root(tmp_path: Path, *, shelf_use: bool) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.uv.workspace]\nmembers = []\n[tool.uv.sources]\nverbs = {{git = "{URL}", tag = "old", subdirectory = "packages/verbs"}}'
    )
    fixture = tmp_path / "evals/architecture-review/fixture"
    fixture.mkdir(parents=True)
    dependencies = '["any-gate"]' if shelf_use else '["requests"]'
    (fixture / "pyproject.toml").write_text(f"[project]\ndependencies = {dependencies}")
    entries = discover(tmp_path, TARGET)
    root = [entry for entry in entries if entry.project == "."]
    assert len(root) == 1
    assert root[0].status == "ready"
    nested = [entry for entry in entries if entry.project != "."]
    assert len(nested) == (2 if shelf_use else 0)
    assert {entry.decision_id for entry in nested} == ({"evals/architecture-review/fixture/shelf-snapshot"} if shelf_use else set())


def test_excluded_shelf_project_is_an_independent_ready_owner(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\nexclude = ["packages/excluded"]')
    excluded = tmp_path / "packages/excluded"
    excluded.mkdir(parents=True)
    (excluded / "pyproject.toml").write_text(f'[tool.uv.sources]\nverbs = {{git = "{URL}", tag = "old", subdirectory = "packages/verbs"}}')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "ready"
    assert entry.decision_id == "packages/excluded/shelf-snapshot"
