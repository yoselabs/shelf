from __future__ import annotations

import json
import shutil
import sys
import tempfile
from typing import TYPE_CHECKING

import pytest
from blueprint.config import RatchetEntry
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.testing import run_cli

from blueprint import floor_adoption, ratchet, record_history

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Iterable
    from pathlib import Path

    from blueprint.tally import Row
    from blueprint.testing import Repo

_COMMAND = "import pathlib;print(pathlib.Path('measure.json').read_text())"
_LAYOUT = "layout.service-structure"


def test_base_measurements_work_below_a_symlinked_temporary_directory(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _history_service(repo, 850)
    repo.write(".beads/.gitignore", "*.jsonl\n")
    _history_branch(repo)
    alias = repo.root.parent / "temporary-alias"
    alias.symlink_to(repo.root.parent / "tmp", target_is_directory=True)
    monkeypatch.setattr(tempfile, "tempdir", str(alias))
    row = _history_row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    with record_history.History(repo.root).tree() as tree:
        assert tree == tree.resolve()
        assert (tree / ".beads/.gitignore").read_text() == "*.jsonl\n"


@pytest.mark.parametrize("target", ["../outside", "/outside"])
def test_base_snapshot_refuses_escaping_symlink_targets(repo: Repo, target: str) -> None:
    (repo.root / "link").symlink_to(target)
    _history_branch(repo)
    with pytest.raises(ValueError, match="base symlink leaves its snapshot"), record_history.History(repo.root).tree():
        pytest.fail("escaped snapshot was accepted")


def test_base_snapshot_refuses_an_escaping_path(repo: Repo) -> None:
    repo.write("safe.txt", "inside\n")
    _history_branch(repo)

    def escaped_blobs(_repo: Path, _base: str, _paths: Iterable[str]) -> Iterable[tuple[str, bytes]]:
        return [("../outside.txt", b"outside\n")]

    with pytest.raises(ValueError, match="base path leaves its snapshot"), record_history.History(repo.root, blobs=escaped_blobs).tree():
        pytest.fail("escaped snapshot was accepted")


def _history_ratchet(repo: Repo, value: object, record: object | None = None) -> None:
    argv = json.dumps([sys.executable, "-c", _COMMAND])
    repo.write(".config/blueprint.toml", f'[[ratchet]]\nname = "count"\ncommand = {argv}\n')
    repo.write("measure.json", json.dumps(value))
    if record is not None:
        repo.write(ratchet.RECORD, json.dumps({"count": record}))


def _history_branch(repo: Repo) -> None:
    repo.commit()
    repo.git("checkout", "-qb", "work")


def _history_row(repo: Repo) -> Row:
    return next(row for row in run(repo.root, concern="gate", env=repo.env).rows if row.id == "gate.ratchets")


def _history_cli(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return run_cli(["gate", "ratchet", "--repo", str(repo.root), *args])


@pytest.mark.parametrize(
    ("old", "raised"),
    [(5, 9999), ({"a.py": 5}, {"a.py": 9999}), ({"a.py": 5}, {"a.py": 5, "b.py": 1})],
)
def test_hand_raising_a_record_cannot_hide_growth_from_blueprint(repo: Repo, old: object, raised: object) -> None:
    _history_ratchet(repo, old, old)
    _history_branch(repo)
    repo.write("measure.json", json.dumps(raised))
    assert _history_row(repo).verdict is Verdict.FAILING
    repo.write(ratchet.RECORD, json.dumps({"count": raised}))
    row = _history_row(repo)
    assert row.verdict is Verdict.FAILING
    assert "base allows" in row.evidence
    assert _history_cli(repo).returncode == 1
    assert _history_cli(repo, "--lock").returncode == 1


def test_even_unused_headroom_in_a_record_is_refused(repo: Repo) -> None:
    _history_ratchet(repo, 5, 5)
    _history_branch(repo)
    repo.write(ratchet.RECORD, '{"count": 9999}')
    assert _history_row(repo).verdict is Verdict.FAILING


@pytest.mark.parametrize("first_record", [True, False])
def test_new_ratchets_and_first_recordings_use_the_base_content(repo: Repo, *, first_record: bool) -> None:
    _history_ratchet(repo, 5)
    if not first_record:
        repo.write(".config/blueprint.toml", "")
    _history_branch(repo)
    _history_ratchet(repo, 4)
    assert _history_cli(repo, "--lock").returncode == 0
    assert _history_row(repo).verdict is Verdict.PASSING
    repo.write("measure.json", "6")
    repo.write(ratchet.RECORD, '{"count": 6}')
    assert _history_row(repo).verdict is Verdict.FAILING


def test_existing_base_counts_are_kept_even_when_they_exceed_the_measurement(repo: Repo) -> None:
    _history_ratchet(repo, 5, 9999)
    _history_branch(repo)
    assert _history_row(repo).verdict is Verdict.PASSING
    assert _history_cli(repo, "--lock").returncode == 0
    assert json.loads((repo.root / ratchet.RECORD).read_text()) == {"count": 5}
    assert _history_row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("committed", [False, True])
def test_no_base_keeps_local_recording_and_lowering_available(repo: Repo, *, committed: bool) -> None:
    _history_ratchet(repo, 5)
    if committed:
        repo.git("checkout", "-qb", "topic")
        repo.commit()
    assert _history_cli(repo, "--lock").returncode == 0
    repo.write("measure.json", "4")
    assert _history_cli(repo, "--lock").returncode == 0
    assert _history_row(repo).verdict is Verdict.PASSING


@pytest.mark.parametrize("recorded", [False, True])
@pytest.mark.parametrize("committed_move", [False, True])
def test_keyed_records_follow_the_ledgers_file_moves(repo: Repo, *, recorded: bool, committed_move: bool) -> None:
    _history_ratchet(repo, {"src/old.py": 5}, {"src/old.py": 5})
    if not recorded:
        (repo.root / ratchet.RECORD).unlink()
    repo.write("src/old.py", "x = 1\n")
    _history_branch(repo)
    repo.git("mv", "src/old.py", "src/new.py")
    repo.write("measure.json", '{"src/new.py": 5}')
    repo.write(ratchet.RECORD, '{"count": {"src/new.py": 5}}')
    if committed_move:
        repo.commit()
    assert _history_row(repo).verdict is Verdict.PASSING
    assert _history_cli(repo, "--lock").returncode == 0


def _history_service(repo: Repo, lines: int) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("src/app/big.py", "x = 1\n" * lines)
    repo.write("tests/test_app.py", "")


def test_blueprints_measured_sizes_cannot_be_raised_by_hand(repo: Repo) -> None:
    _history_service(repo, 850)
    repo.write(ratchet.RECORD, json.dumps({_LAYOUT: {"src/app/big.py": 850}}))
    _history_branch(repo)
    repo.write("src/app/big.py", "x = 1\n" * 900)
    repo.write(ratchet.RECORD, json.dumps({_LAYOUT: {"src/app/big.py": 900}}))
    row = _history_row(repo)
    assert row.verdict is Verdict.FAILING
    assert "base allows" in row.evidence
    assert _history_cli(repo, "--lock").returncode == 1


def test_blueprints_first_size_record_uses_the_base_and_can_be_lowered(repo: Repo) -> None:
    _history_service(repo, 900)
    _history_branch(repo)
    repo.write("src/app/big.py", "x = 1\n" * 850)
    assert _history_cli(repo, "--lock").returncode == 0
    assert _history_row(repo).verdict is Verdict.PASSING
    assert json.loads((repo.root / ratchet.RECORD).read_text())[_LAYOUT] == {"src/app/big.py": 850}


def test_a_new_size_key_cannot_be_first_recorded_above_the_base(repo: Repo) -> None:
    _history_service(repo, 850)
    _history_branch(repo)
    repo.write("src/app/other.py", "x = 1\n" * 900)
    done = _history_cli(repo, "--lock")
    assert done.returncode == 1
    assert "base allows" in done.stdout
    assert not (repo.root / ratchet.RECORD).exists()


def test_undeclared_counts_added_to_the_record_are_also_checked(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    _history_branch(repo)
    repo.write(ratchet.RECORD, '{"invented": 9999}')
    assert _history_row(repo).verdict is Verdict.FAILING
    assert _history_cli(repo).returncode == 1


def test_deleting_the_record_does_not_allow_a_larger_first_recording(repo: Repo) -> None:
    _history_ratchet(repo, 5, 5)
    _history_branch(repo)
    (repo.root / ratchet.RECORD).unlink()
    repo.write("measure.json", "6")
    assert _history_cli(repo, "--lock").returncode == 1
    assert not (repo.root / ratchet.RECORD).exists()


def test_injected_measurements_share_base_allowances_and_can_lock_lower(repo: Repo) -> None:
    repo.write(ratchet.RECORD, '{"owned": 5}')
    _history_branch(repo)
    code, lines = ratchet.command(repo.root, (), repo.env, lock_it=True, own=ratchet.Owned({"owned": 4}))
    assert code == 0, lines
    assert json.loads((repo.root / ratchet.RECORD).read_text()) == {"owned": 4}
    code, lines = ratchet.command(repo.root, (), repo.env, lock_it=False, own=ratchet.Owned({"owned": 6}))
    assert code == 1, lines


def _measured(tree: Path) -> dict[str, int]:
    return {"owned": int((tree / "measure.json").read_text())}


def test_injected_first_measurements_can_use_base_content(repo: Repo) -> None:
    repo.write("measure.json", "5")
    _history_branch(repo)
    repo.write("measure.json", "4")
    code, lines = ratchet.command(
        repo.root,
        (),
        repo.env,
        lock_it=True,
        own=ratchet.Owned({"owned": 4}, _measured),
    )
    assert code == 0, lines
    assert json.loads((repo.root / ratchet.RECORD).read_text()) == {"owned": 4}


def test_an_unmeasurable_base_refuses_to_record_new_debt(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    _history_branch(repo)
    repo.write("new_measure.py", "print(5)\n")
    entry = RatchetEntry("count", (sys.executable, "new_measure.py"))
    code, lines = ratchet.command(repo.root, (entry,), repo.env, lock_it=True)
    assert code == 1
    assert "cannot measure the base" in "\n".join(lines)
    assert not (repo.root / ratchet.RECORD).exists()


@pytest.mark.parametrize("handwritten", [False, True])
def test_first_css_size_record_counts_only_formatter_expansion(repo: Repo, *, handwritten: bool) -> None:
    repo.write("package.json", '{"name":"app"}')
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("biome.json", '{"formatter":{"indentStyle":"space","lineWidth":140}}')
    repo.declare_module(".")
    repo.write("src/style.css", ".item { color: red; }\n" * 300)
    _history_branch(repo)
    repo.write("src/style.css", ".item {\n  color: red;\n}\n" * 300 + (".added { color: blue; }\n" if handwritten else ""))
    pnpm = repo.bin_dir / "pnpm"
    pnpm.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    pnpm.chmod(0o755)
    floor_adoption.freeze_sizes(repo.root, repo.env)
    if handwritten:
        assert not (repo.root / ratchet.RECORD).exists()
    else:
        assert json.loads((repo.root / ratchet.RECORD).read_text())[_LAYOUT] == {"src/style.css": 900}
        assert _history_row(repo).verdict is Verdict.PASSING
        repo.write("src/style.css", (repo.root / "src/style.css").read_text() + ".added { color: blue; }\n")
        assert _history_row(repo).verdict is Verdict.FAILING


def test_an_unformatted_file_gets_no_allowance_from_its_formatted_base(repo: Repo) -> None:
    repo.write("package.json", '{"name":"app"}')
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("biome.json", '{"formatter":{"indentStyle":"space","lineWidth":140}}')
    repo.declare_module(".")
    repo.write("src/style.css", ".item { color: red; }\n" * 300)
    _history_branch(repo)
    repo.write("src/style.css", ".item { color: red; }\n" * 850)
    pnpm = repo.bin_dir / "pnpm"
    pnpm.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    pnpm.chmod(0o755)
    floor_adoption.freeze_sizes(repo.root, repo.env)
    assert not (repo.root / ratchet.RECORD).exists()


@pytest.mark.parametrize("suffix", ["js", "jsx", "ts", "tsx", "mjs", "cjs", "css"])
@pytest.mark.parametrize("minimal_path", [False, True])
def test_unchanged_oversize_files_need_no_formatter_but_growth_and_raised_records_fail(
    repo: Repo, suffix: str, *, minimal_path: bool
) -> None:
    repo.write("package.json", '{"name":"app"}')
    path = f"src/big.{suffix}"
    text = ".item { color: red; }\n" if suffix == "css" else "const item=1;\n"
    repo.write(path, text * 824)
    _history_branch(repo)
    if minimal_path:
        git = shutil.which("git")
        assert git is not None
        tools = repo.bin_dir.parent / "minimal-bin"
        tools.mkdir()
        (tools / "git").symlink_to(git)
        repo.env.update(PATH=str(tools), HOME=str(repo.root))
    row = _history_row(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
    repo.write(ratchet.RECORD, json.dumps({_LAYOUT: {path: 825}}))
    row = _history_row(repo)
    assert row.verdict is Verdict.FAILING
    assert "base allows" in row.evidence
    (repo.root / ratchet.RECORD).unlink()
    repo.write(path, text * 825)
    row = _history_row(repo)
    assert row.verdict is Verdict.FAILING
