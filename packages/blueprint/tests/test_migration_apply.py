"""Approval validates the entire proposal and returns patches without publishing them."""

from __future__ import annotations

import os
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from blueprint import plan, shelf_sources
from blueprint.migration_apply import PrepareError, prepare_patch
from blueprint.model import Profile
from blueprint.runner import Run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.migration import MigrationPlan


def _proposal(repo: Path) -> MigrationPlan:
    (repo / "pyproject.toml").write_bytes(
        b'[tool.uv.sources]\r\nany-agent = { git = "https://github.com/yoselabs/shelf", '
        b'subdirectory = "packages/any-agent", tag = "blueprint-v0.1" } # held\r\n'
    )
    run = Run(Profile("library", (), (), (), None), "set", (), ())
    return plan.build(run, repo=repo, target="blueprint-v1")


def test_approved_patch_preserves_original_until_caller_publishes(tmp_path: Path) -> None:
    value = _proposal(tmp_path)
    path = tmp_path / "pyproject.toml"
    before = path.read_bytes()
    assert prepare_patch(tmp_path, value, value.digest) == {
        "pyproject.toml": before.decode().replace('tag = "blueprint-v0.1"', 'tag = "blueprint-v1"')
    }
    assert path.read_bytes() == before


@pytest.mark.parametrize("cause", ["stale", "edited", "blocked", "decision", "unsupported", "snapshot", "unpatchable"])
def test_invalid_approval_writes_nothing(tmp_path: Path, cause: str) -> None:
    value = _proposal(tmp_path)
    entry = value.entries[0]
    approved = value.digest
    expected = cause
    if cause == "stale":
        value = replace(value, target="another-target")
    elif cause == "edited":
        path = tmp_path / "pyproject.toml"
        path.write_bytes(path.read_bytes() + b"# changed\n")
        expected = "dirty"
    elif cause == "blocked":
        value = replace(value, entries=(replace(entry, status="blocked"),))
    elif cause == "decision":
        value = replace(value, entries=(replace(entry, kind="decision"),))
    elif cause == "unsupported":
        value = replace(value, entries=(replace(entry, selector="project.dependencies[0]"),))
    elif cause == "snapshot":
        value = replace(value, file_snapshots=(), file_identities=())
    elif cause == "unpatchable":
        value = replace(value, entries=(replace(entry, before="unexpected"),))
        expected = "expected"
    if cause != "stale":
        approved = value.digest
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    with pytest.raises(PrepareError, match=expected):
        prepare_patch(tmp_path, value, approved)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before


@pytest.mark.parametrize("filename", ["../pyproject.toml", "/pyproject.toml", "link/pyproject.toml", "manifest-link", "directory"])
def test_unsafe_paths_are_refused_before_reading_or_patching(tmp_path: Path, filename: str) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    value = _proposal(repo)
    (repo / "link").symlink_to(tmp_path, target_is_directory=True)
    (repo / "directory").mkdir()
    outside = tmp_path / "pyproject.toml"
    outside.write_text("# outside\n", encoding="utf-8")
    (repo / "manifest-link").symlink_to(outside)
    entry = replace(value.entries[0], file=filename)
    value = replace(value, entries=(entry,), file_snapshots=((filename, b"# outside\n"),), file_identities=((filename, (0, 0, 1)),))
    before = (repo / "pyproject.toml").read_bytes()
    with pytest.raises(PrepareError, match=r"path|symlink|regular"):
        prepare_patch(repo, value, value.digest)
    assert outside.read_text(encoding="utf-8") == "# outside\n"
    assert (repo / "pyproject.toml").read_bytes() == before


def test_a_later_invalid_edit_prevents_returning_a_partial_patch(tmp_path: Path) -> None:
    value = _proposal(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    second_plan = _proposal(other)
    second = second_plan.entries[0]
    bad = replace(second, file="other/pyproject.toml", before="wrong")
    value = replace(
        value,
        entries=(*value.entries, bad),
        file_snapshots=(*value.file_snapshots, (bad.file, (other / "pyproject.toml").read_bytes())),
        file_identities=(*value.file_identities, (bad.file, second_plan.file_identities[0][1])),
    )
    before = {p: p.read_bytes() for p in tmp_path.rglob("pyproject.toml")}
    with pytest.raises(PrepareError, match="expected"):
        prepare_patch(tmp_path, value, value.digest)
    assert {p: p.read_bytes() for p in tmp_path.rglob("pyproject.toml")} == before


def test_new_member_manifest_invalidates_approved_discovery(tmp_path: Path) -> None:
    value = _proposal(tmp_path)
    member = tmp_path / "member"
    member.mkdir()
    _proposal(member)
    before = {p: p.read_bytes() for p in tmp_path.rglob("pyproject.toml")}
    with pytest.raises(PrepareError, match="stale"):
        prepare_patch(tmp_path, value, value.digest)
    assert {p: p.read_bytes() for p in tmp_path.rglob("pyproject.toml")} == before


def test_policy_change_invalidates_approval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    value = _proposal(tmp_path)
    monkeypatch.setattr(shelf_sources, "renamed", lambda: {"unreferenced-old": "unreferenced-new"})
    with pytest.raises(PrepareError, match="stale"):
        prepare_patch(tmp_path, value, value.digest)


@pytest.mark.parametrize("replacement", ["hardlink", "fifo", "same-bytes-new-inode"])
def test_replaced_file_identity_is_refused(tmp_path: Path, replacement: str) -> None:
    value = _proposal(tmp_path)
    path = tmp_path / "pyproject.toml"
    original = path.read_bytes()
    if replacement == "hardlink":
        os.link(path, tmp_path / "alias")
    else:
        path.rename(tmp_path / "original")
        if replacement == "fifo":
            os.mkfifo(path)
        else:
            path.write_bytes(original)
    with pytest.raises(PrepareError, match=r"hardlink|regular|identity"):
        prepare_patch(tmp_path, value, value.digest)
    assert (tmp_path / "alias" if replacement == "hardlink" else tmp_path / "original").read_bytes() == original


def test_duplicate_casefolded_snapshot_keys_are_refused(tmp_path: Path) -> None:
    value = _proposal(tmp_path)
    with pytest.raises(ValueError, match="duplicate"):
        replace(value, file_snapshots=(*value.file_snapshots, ("PYPROJECT.toml", value.file_snapshots[0][1])))


def test_patch_must_target_reviewed_tag_and_canonical_shelf_source(tmp_path: Path) -> None:
    value = _proposal(tmp_path)
    wrong_tag = replace(value.entries[0], after="unreviewed")
    wrong_plan = replace(value, entries=(wrong_tag,))
    with pytest.raises(PrepareError, match="unsupported"):
        prepare_patch(tmp_path, wrong_plan, wrong_plan.digest)
    path = tmp_path / "pyproject.toml"
    path.write_bytes(path.read_bytes().replace(b"yoselabs/shelf", b"foreign/project"))
    with pytest.raises(PrepareError, match=r"dirty|stale|shelf"):
        prepare_patch(tmp_path, value, value.digest)
