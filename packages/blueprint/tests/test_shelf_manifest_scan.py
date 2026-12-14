"""The manifest scanner bounds filesystem work to declared patterns."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from blueprint.shelf_discovery import discover
from blueprint.shelf_manifest_scan import raw_shelf_signal, scan_children, workspace_members

if TYPE_CHECKING:
    from pathlib import Path


def test_workspace_glob_expansion_follows_literal_prefix_and_caps_depth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prefix = tmp_path / "packages/plugins"
    shallow = prefix / "lib1"
    shallow.mkdir(parents=True)
    deep = prefix.joinpath(*[f"nested{index}" for index in range(40)]) / "lib2"
    deep.mkdir(parents=True)
    original = os.scandir
    visited = []

    def scandir(path):
        assert path.is_relative_to(prefix)
        visited.append(path)
        return original(path)

    monkeypatch.setattr(os, "scandir", scandir)
    members = workspace_members(tmp_path, {"members": ["packages/plugins/**/lib?"]})
    assert members == {shallow}
    assert max(len(path.relative_to(tmp_path).parts) for path in visited) <= 32


@pytest.mark.parametrize("field", ["members", "exclude"])
@pytest.mark.parametrize("value", [123, "packages/*", [123]])
def test_workspace_glob_types_fail_loudly(tmp_path: Path, field: str, value: object) -> None:
    with pytest.raises(TypeError, match="workspace"):
        workspace_members(tmp_path, {field: value})


def test_scan_stats_each_entry_once_without_following_symlinks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    child = tmp_path / "child"
    child.mkdir()
    (tmp_path / "linked").symlink_to(child, target_is_directory=True)
    (tmp_path / "node_modules").mkdir()
    original = os.scandir
    calls = []

    class TrackedEntry:
        def __init__(self, entry):
            self.entry = entry
            self.name = entry.name
            self.path = entry.path

        def stat(self, *, follow_symlinks: bool):
            assert not follow_symlinks
            calls.append(self.name)
            return self.entry.stat(follow_symlinks=follow_symlinks)

    class TrackedScan:
        def __enter__(self):
            self.stream = original(tmp_path)
            return (TrackedEntry(entry) for entry in self.stream)

        def __exit__(self, *_args):
            self.stream.close()

    monkeypatch.setattr(os, "scandir", lambda _path: TrackedScan())
    assert scan_children(tmp_path) == [(child, True), (tmp_path / "linked", False)]
    assert sorted(calls) == ["child", "linked"]


@pytest.mark.parametrize(
    "manifest",
    [
        '[tool.uv.sources]\ncustom = {git = "git+ssh://git@github.com/yoselabs/shelf"}',
        '[tool.uv.sources]\ncustom = {git = "git@github.com:yoselabs/shelf.git"}',
        '[tool.uv.sources]\ncustom = {git = "https://github.com/YoseLabs/shelf"}',
        '[tool.uv.sources]\ncustom = {git = "https://www.github.com/yoselabs/shelf"}',
        '[tool.uv.sources]\ncustom = {git = "https://github.com/fork/shelf"}',
        '[tool.uv.sources]\nmylib = {path = "shelf/packages/mylib"}',
        "[tool.uv.sources]\nmylib = {path = 'shelf'}",
        '[tool.uv.sources]\nmylib = {path = "../shelf/packages/mylib"}',
        '[tool.uv.sources]\nany-agent = {path = "../local"}',
        '[tool.uv.sources]\nany-mcp = {path = "../local"}',
        '[tool.uv.sources]\nAny_Gate = {path = "../local"}',
        '[tool.uv.sources.any-gate]\npath = "../local"',
        '[tool.uv.sources."any-gate"]\npath = "../local"',
        'tool.uv.sources.verbs = {path = "../local"}',
        '[tool.uv]\nsources.verbs = {path = "../local"}',
        'tool = {uv = {sources.verbs = {path = "../local"}}}',
        '[project]\ndependencies = ["mylib @ git+https://github.com/YoseLabs/a2kit"]',
        '[project]\ndependencies = ["mylib @ ../shelf"]',
    ],
)
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_raw_scan_covers_parser_blocked_spellings(tmp_path: Path, manifest: str, encoding: str) -> None:
    (tmp_path / "pyproject.toml").write_text(manifest)
    entries = discover(tmp_path, "blueprint-v0.43.10")
    assert entries
    assert all(entry.status == "blocked" for entry in entries)
    malformed = (manifest + "\nbroken[").encode(encoding)
    assert raw_shelf_signal(malformed, {"any-gate", "verbs"}, repository="github.com/yoselabs/shelf")
    (tmp_path / "pyproject.toml").write_bytes(malformed)
    malformed_entries = discover(tmp_path, "blueprint-v0.43.10")
    assert malformed_entries
    assert all(entry.status == "blocked" for entry in malformed_entries)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_raw_scan_ignores_unrelated_dotted_header(tmp_path: Path, encoding: str) -> None:
    malformed = '[tool.uv.sources.requests]\npath = "../local"\nbroken['.encode(encoding)
    assert not raw_shelf_signal(malformed, {"any-gate", "verbs"}, repository="github.com/yoselabs/shelf")
    (tmp_path / "pyproject.toml").write_bytes(malformed)
    assert discover(tmp_path, "blueprint-v0.43.10") == ()
