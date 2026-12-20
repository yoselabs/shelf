"""any_proc.testing.runnable_tool: a host tool a test may use is one that starts from a plain folder, not one that is only on PATH."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from any_proc.testing import runnable_tool

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _tool(bin_dir: Path, name: str, body: str) -> Path:
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / name
    script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    script.chmod(0o755)
    return script


def _on_path(monkeypatch: pytest.MonkeyPatch, bin_dir: Path) -> None:
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def test_a_tool_that_starts_is_returned_by_its_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = _tool(tmp_path / "bin", "fine-tool", "echo 1.0.0")
    _on_path(monkeypatch, script.parent)
    assert runnable_tool("fine-tool") == str(script)


def test_a_tool_that_is_not_on_the_path_is_none(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _on_path(monkeypatch, tmp_path)
    assert runnable_tool("no-such-tool-anywhere") is None


def test_a_shim_with_no_version_selected_is_none_though_it_is_on_the_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The mise failure: the shim is found, then exits non-zero because no version is selected for the folder."""
    _tool(tmp_path / "bin", "shim-tool", "echo 'no version is set' >&2\nexit 1")
    _on_path(monkeypatch, tmp_path / "bin")
    assert runnable_tool("shim-tool") is None


def test_the_probe_starts_the_tool_from_an_empty_folder_that_is_not_the_callers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = tmp_path / "cwd-seen"
    _tool(tmp_path / "bin", "where-tool", f'pwd > "{seen}"\nls -A | wc -l >> "{seen}"')
    _on_path(monkeypatch, tmp_path / "bin")
    monkeypatch.chdir(tmp_path)
    assert runnable_tool("where-tool") is not None
    folder, entries = seen.read_text(encoding="utf-8").split()
    assert os.path.realpath(folder) != os.path.realpath(tmp_path)
    assert entries == "0"


def test_a_tool_that_hangs_is_none_after_the_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _tool(tmp_path / "bin", "hang-tool", "exec sleep 60")
    _on_path(monkeypatch, tmp_path / "bin")
    assert runnable_tool("hang-tool", timeout=0.5) is None


def test_a_file_that_cannot_be_executed_is_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = _tool(tmp_path / "bin", "bad-tool", "echo hi")
    bad.write_text("not a program\n", encoding="utf-8")
    _on_path(monkeypatch, tmp_path / "bin")
    assert runnable_tool("bad-tool") is None
