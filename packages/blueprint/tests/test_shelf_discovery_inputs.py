"""Bounded manifest traversal and relevant unreadable-input diagnostics."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from blueprint import shelf_sources
from blueprint.shelf_discovery import discover

if TYPE_CHECKING:
    from pathlib import Path

URL = "https://github.com/yoselabs/shelf"
TARGET = "blueprint-v0.43.10"


@pytest.mark.parametrize("kind", ["invalid TOML", "hardlink", "symlink"])
@pytest.mark.parametrize("signal", ["", URL, "verbs", "any-gate", "adverbs"])
def test_unusable_manifests_block_only_when_raw_bytes_signal_shelf(tmp_path: Path, kind: str, signal: str) -> None:
    manifest = tmp_path / "pyproject.toml"
    text = f'# {signal}\n[project]\nname = "unrelated"\n'
    if kind == "invalid TOML":
        manifest.write_text(text + "invalid TOML[")
    else:
        target = tmp_path / "original.toml"
        target.write_text(text)
        if kind == "hardlink":
            manifest.hardlink_to(target)
        else:
            manifest.symlink_to(target)
    entries = discover(tmp_path, TARGET)
    if signal in ("", "adverbs"):
        assert entries == ()
    else:
        (entry,) = entries
        assert entry.status == "blocked"
        assert kind in entry.reason
        assert "cannot parse TOML manifest" not in entry.reason


@pytest.mark.parametrize("tag", ["123", "true", '["old"]', '{ value = "old" }'])
def test_non_string_tag_has_a_blocker_and_visible_before(tmp_path: Path, tag: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f'[tool.uv.sources]\nverbs = {{git = "{URL}", tag = {tag}, subdirectory = "packages/verbs"}}')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert entry.before is not None
    assert "string tag" in entry.reason


def test_discovery_caps_depth_but_keeps_reading_test_fixtures(tmp_path: Path) -> None:
    fixture = tmp_path / "tests/testdata/pyproject.toml"
    fixture.parent.mkdir(parents=True)
    fixture.write_text('[project]\ndependencies = ["any-gate"]')
    deep = tmp_path.joinpath(*[f"level{index}" for index in range(40)]) / "pyproject.toml"
    deep.parent.mkdir(parents=True)
    deep.write_text('[project]\ndependencies = ["any-gate"]')
    entries = discover(tmp_path, TARGET)
    assert any(entry.file == "tests/testdata/pyproject.toml" for entry in entries)
    assert any(entry.status == "blocked" and "depth" in entry.reason for entry in entries)


def test_workspace_glob_read_error_is_a_manifest_enumeration_blocker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/**"]\n'
        f'[tool.uv.sources]\nverbs = {{git = "{URL}", tag = "old", subdirectory = "packages/verbs"}}'
    )
    denied = tmp_path / "packages/denied"
    denied.mkdir(parents=True)
    original = os.scandir

    def scandir(path):
        if path == denied:
            raise PermissionError(13, "simulated unreadable directory", str(path))
        return original(path)

    monkeypatch.setattr(os, "scandir", scandir)
    entries = discover(tmp_path, TARGET)
    assert entries
    assert all(entry.status == "blocked" for entry in entries)
    assert any("cannot enumerate" in entry.reason for entry in entries)


def test_looping_manifest_symlink_blocks_when_shelf_use_cannot_be_inspected(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").symlink_to("pyproject.toml")
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert "cannot inspect" in entry.reason


def test_invalid_manifest_detects_configured_fork_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "canonical_url", lambda: "https://gitlab.example/team/library")
    (tmp_path / "pyproject.toml").write_text('dependency = "git+ssh://git@gitlab.example/team/library"\nbroken[')
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"


def test_manifest_symlink_raw_signal_is_checked_outside_repo_without_suffix(tmp_path: Path) -> None:
    repo = tmp_path / "consumer"
    repo.mkdir()
    target = tmp_path / "manifest"
    target.write_text(f'# {URL}\n[project]\nname = "consumer"')
    (repo / "pyproject.toml").symlink_to(target)
    (entry,) = discover(repo, TARGET)
    assert entry.status == "blocked"
    assert "symlink" in entry.reason


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "invalid TOML"])
@pytest.mark.parametrize(
    "source",
    [
        'custom = {git = "git+ssh://git@github.com/yoselabs/shelf"}',
        'custom = {git = "git@github.com:yoselabs/shelf.git"}',
        'custom = {git = "https://github.com/YoseLabs/shelf"}',
        'custom = {git = "https://www.github.com/yoselabs/shelf"}',
        'custom = {git = "https://github.com/fork/shelf"}',
        'any-agent = {path = "../local"}',
        'any-mcp = {path = "../local"}',
        'Any_Gate = {path = "../local"}',
        'any_gate = {path = "../local"}',
        'mylib = {path = "shelf/packages/mylib"}',
        'mylib = {path = "shelf"}',
    ],
)
def test_unusable_manifest_variant_shelf_use_blocks(tmp_path: Path, kind: str, source: str) -> None:
    manifest = tmp_path / "pyproject.toml"
    text = "[tool.uv.sources]\n" + source
    if kind == "invalid TOML":
        manifest.write_text(text + "\nbroken[")
    else:
        target = tmp_path / "original.toml"
        target.write_text(text)
        if kind == "symlink":
            manifest.symlink_to(target)
        else:
            manifest.hardlink_to(target)
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert kind in entry.reason
    assert "shelf" in entry.reason


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_invalid_manifest_raw_tokens_are_case_insensitive(tmp_path: Path, encoding: str) -> None:
    (tmp_path / "pyproject.toml").write_bytes("Any_Gate = [broken".encode(encoding))
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"


@pytest.mark.parametrize("prefix_signal,suffix_signal", [("", "\n# any-gate"), ("# any-gate\n", ""), ("", "")])
@pytest.mark.parametrize("kind", ["regular", "symlink", "hardlink"])
def test_oversized_manifest_blocks_regardless_of_signal_position(tmp_path: Path, prefix_signal: str, suffix_signal: str, kind: str) -> None:
    prefix = prefix_signal + "#" + "x" * (2 * 1024 * 1024)
    manifest = tmp_path / "pyproject.toml"
    target = manifest if kind == "regular" else tmp_path / "original.toml"
    target.write_text(prefix + suffix_signal)
    if kind == "symlink":
        manifest.symlink_to(target)
    elif kind == "hardlink":
        manifest.hardlink_to(target)
    (entry,) = discover(tmp_path, TARGET)
    assert entry.status == "blocked"
    assert entry.file == "pyproject.toml"
    assert "pyproject.toml" in entry.reason
    assert "too large: cannot rule out shelf use" in entry.reason
    assert str(2 * 1024 * 1024) in entry.reason


def test_dangling_manifest_symlink_has_no_shelf_bytes_to_classify(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").symlink_to("missing.toml")
    assert discover(tmp_path, TARGET) == ()


def test_external_manifest_symlink_is_never_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    external = tmp_path / "external.toml"
    external.write_text('[project]\nname = "unrelated"')
    (repo / "pyproject.toml").symlink_to(external)
    original = type(repo).open

    def open_path(path, *args, **kwargs):
        assert path != external
        return original(path, *args, **kwargs)

    monkeypatch.setattr(type(repo), "open", open_path)
    (entry,) = discover(repo, TARGET)
    assert entry.status == "blocked"
    assert "points outside the repo" in entry.reason


@pytest.mark.parametrize("populated", [False, True])
def test_depth_cutoff_reports_once_only_for_potential_manifests(tmp_path: Path, *, populated: bool) -> None:
    boundary = tmp_path.joinpath(*[f"level{i}" for i in range(32)])
    for name in ("one", "two", "three"):
        child = boundary / name
        child.mkdir(parents=True)
        if populated:
            (child / "pyproject.toml").write_text('[project]\nname = "unrelated"')
    entries = discover(tmp_path, TARGET)
    assert len(entries) == (1 if populated else 0)
    if populated:
        assert "depth" in entries[0].reason
