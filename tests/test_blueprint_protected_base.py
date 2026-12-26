from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import protected_base

if TYPE_CHECKING:
    from pathlib import Path

RECIPE = ".config/blueprint/guards.just"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True, timeout=60)


def _base(root: Path) -> Path:
    (root / ".config/blueprint").mkdir(parents=True)
    (root / "justfile").write_text("import '.config/blueprint/guards.just'\n\ncheck:\n    make-it-pass\n")
    (root / RECIPE).write_text("protected:\n    real-guard\n")
    (root / "src.py").write_text("x = 1\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def _candidate(root: Path, files: dict[str, str]) -> None:
    _git(root, "checkout", "-q", "-b", "cand")
    for name, text in files.items():
        (root / name).write_text(text)
    _git(root, "commit", "-q", "-am", "candidate")


def _run(root: Path, base: str = "main", candidate: str = "cand") -> int:
    return protected_base.main(["--repo", str(root), "--base", base, "--candidate", candidate])


def test_an_imported_recipe_changed_to_exit_zero_is_refused(tmp_path: Path) -> None:
    root = _base(tmp_path)
    _candidate(root, {RECIPE: "protected:\n    exit 0\n"})
    assert _run(root) == 1


def test_a_candidate_that_touches_no_judge_passes(tmp_path: Path) -> None:
    root = _base(tmp_path)
    _candidate(root, {"src.py": "x = 2\n"})
    assert _run(root) == 0


def test_the_list_is_read_from_the_base_so_the_candidate_cannot_shorten_it(tmp_path: Path) -> None:
    root = _base(tmp_path)
    state = '[[protected]]\npath = "rules/*.json"\nmay = "m"\nstop = "s"\n'
    (root / ".config/blueprint.toml").write_text(state)
    (root / "rules").mkdir()
    (root / "rules/a.json").write_text("{}")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "declare")
    _candidate(root, {".config/blueprint.toml": "", "rules/a.json": "[]"})
    assert _run(root) == 1


def test_a_candidate_that_adds_an_import_is_refused_when_the_new_file_is_a_change_to_the_justfile(tmp_path: Path) -> None:
    root = _base(tmp_path)
    _candidate(root, {"justfile": "import 'evil.just'\n"})
    assert _run(root) == 1


@pytest.mark.parametrize(("base", "candidate"), [("nope", "cand"), ("main", "nope"), ("--help", "cand")])
def test_an_unreadable_ref_refuses(tmp_path: Path, base: str, candidate: str) -> None:
    root = _base(tmp_path)
    _candidate(root, {"src.py": "x = 2\n"})
    assert _run(root, base, candidate) == 2


def test_a_base_with_no_justfile_refuses(tmp_path: Path) -> None:
    root = _base(tmp_path)
    _git(root, "rm", "-q", "justfile")
    _git(root, "commit", "-q", "-m", "drop")
    _candidate(root, {"src.py": "x = 2\n"})
    assert _run(root) == 2


def test_not_a_repo_refuses(tmp_path: Path) -> None:
    assert _run(tmp_path) == 2


def test_approving_the_exact_path_lets_the_owner_through(tmp_path: Path) -> None:
    root = _base(tmp_path)
    _candidate(root, {RECIPE: "protected:\n    exit 0\n"})
    argv = ["--repo", str(root), "--base", "main", "--candidate", "cand", "--approved", RECIPE]
    assert protected_base.main(argv) == 0
