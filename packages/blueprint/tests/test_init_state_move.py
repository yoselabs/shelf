"""The state move's loose ends: the approval line, a non-UTF-8 state file, a failed rename, the layout row (shelf-nbmm.42)."""

from __future__ import annotations

import errno
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import config, protected
from blueprint.concerns.layout.blueprint_toml import judge
from blueprint.model import Context, Verdict
from blueprint.profile import detect, load_state

from packages.blueprint.tests.apply_support import apply_plan

if TYPE_CHECKING:
    from pathlib import Path

_LEGACY = "docs/blueprint/blueprint.toml"
_APPROVED = "BLUEPRINT_PROTECTED_APPROVED="


def _state(*patterns: str) -> str:
    rows = "".join(f'[[protected]]\npath = "{p}"\nmay = "own change"\nstop = "other changes"\n' for p in patterns)
    return f'[profile]\nstacks = ["shell"]\n{rows}'


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True, timeout=60)


def _committed_with_upstream(root: Path) -> None:
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "branch", "upstream")
    _git(root, "branch", "--set-upstream-to=upstream", "main")


def test_a_move_without_protected_rows_prints_no_approval_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / _LEGACY).parent.mkdir(parents=True)
    (tmp_path / _LEGACY).write_text(_state())
    assert apply_plan(tmp_path, {"PATH": ""}, hooks=False, beads=False) == 0
    assert "protected" not in capsys.readouterr().out


@pytest.mark.parametrize("pattern", ["tests/rules.json", "AGENTS.md"])
def test_the_printed_approval_line_turns_the_protected_gate_green(tmp_path: Path, pattern: str, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / _LEGACY).parent.mkdir(parents=True)
    (tmp_path / _LEGACY).write_text(_state(pattern))
    _committed_with_upstream(tmp_path)
    assert apply_plan(tmp_path, {"PATH": ""}, hooks=False, beads=False) == 0
    printed = [line for line in capsys.readouterr().out.splitlines() if line.startswith(_APPROVED)]
    assert len(printed) == 1
    approved = printed[0].removeprefix(_APPROVED)
    assert protected.main(["--repo", str(tmp_path)]) == 1
    assert protected.main(["--repo", str(tmp_path), "--approved", approved]) == 0
    assert {_LEGACY, config.STATE_FILE} <= set(approved.split(","))


def test_a_state_file_that_is_not_utf8_is_a_state_conflict(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "blueprint.toml").write_bytes(b'[profile]\nstacks = ["shell"]\n# \xff\xfe\n')
    assert apply_plan(tmp_path, {"PATH": ""}, hooks=False, beads=False) == 2
    assert "state conflict: blueprint.toml" in capsys.readouterr().err
    assert (tmp_path / "blueprint.toml").is_file()


@pytest.mark.parametrize("config_exists", [True, False])
def test_a_failed_rename_keeps_an_existing_config_folder_and_its_own_error(
    tmp_path: Path, config_exists: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "blueprint.toml"
    source.write_text(_state())
    if config_exists:
        (tmp_path / ".config").mkdir()
        (tmp_path / ".config/other.toml").write_text("keep = 1\n")
    original = type(source).rename

    def rename(path: Path, target: Path) -> Path:
        if path == source:
            if not config_exists:
                (target.parent / "stray").write_text("")  # a folder that cannot be removed empty
            raise OSError(errno.EXDEV, "cross-device link")
        return original(path, target)

    monkeypatch.setattr(type(source), "rename", rename)
    assert apply_plan(tmp_path, {"PATH": ""}, hooks=False, beads=False) == 2
    assert "cross-device link" in capsys.readouterr().err
    assert source.is_file()
    if config_exists:
        assert (tmp_path / ".config/other.toml").read_text() == "keep = 1\n"


def test_the_layout_row_fails_a_config_symlink_that_init_refuses(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "blueprint.toml").write_text(_state())
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".config").symlink_to(outside, target_is_directory=True)
    row = judge(Context(repo=root, profile=detect(root, load_state(root)), env={}))
    assert row.verdict is Verdict.FAILING
    assert ".config" in row.evidence
    assert "outside" in row.evidence
