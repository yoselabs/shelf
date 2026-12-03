"""The blind-spot map: a planted defect in a temp copy of every tracked Python file must be reported by pyrefly and by ruff."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint import blind_spots

if TYPE_CHECKING:
    from blueprint.testing import Repo

_TODAY = date(2026, 12, 2)
_PYREFLY = '[tool.pyrefly]\nproject-includes = ["src"]\nuse-ignore-files = false\n'


def _repo(repo: Repo, pyproject: str = _PYREFLY) -> Repo:
    repo.write("pyproject.toml", f'[project]\nname = "x"\nversion = "0"\n\n{pyproject}')
    repo.write("src/ok.py", "x: int = 1\n")
    repo.commit()
    return repo


def test_every_file_reported_by_both_tools_is_not_blind(repo: Repo) -> None:
    assert blind_spots.blind(_repo(repo).root) == {}


def test_a_file_outside_the_type_checkers_includes_is_blind_to_it_alone(repo: Repo) -> None:
    _repo(repo)
    repo.write("scripts/tool.py", "x: int = 1\n")
    assert blind_spots.blind(repo.root) == {"scripts/tool.py": ["pyrefly"]}


def test_an_ignore_errors_header_hides_a_file_from_the_type_checker(repo: Repo) -> None:
    _repo(repo)
    repo.write("src/loud.py", "# pyrefly: ignore-errors\nx: int = 1\n")
    assert blind_spots.blind(repo.root) == {"src/loud.py": ["pyrefly"]}


def test_a_lint_exclude_and_a_file_noqa_hide_a_file_from_ruff(repo: Repo) -> None:
    _repo(repo, _PYREFLY + '\n[tool.ruff]\nextend-exclude = ["src/skipped.py"]\n')
    repo.write("src/skipped.py", "x: int = 1\n")
    repo.write("src/quiet.py", "# ruff: noqa\nx: int = 1\n")
    assert blind_spots.blind(repo.root) == {"src/skipped.py": ["ruff"], "src/quiet.py": ["ruff"]}


def test_the_repo_itself_is_never_written_to(repo: Repo) -> None:
    _repo(repo)
    before = (repo.root / "src/ok.py").read_bytes()
    blind_spots.blind(repo.root)
    assert (repo.root / "src/ok.py").read_bytes() == before
    assert repo.git("status", "--porcelain").strip() == ""


def test_a_blind_file_fails_the_step_and_an_allowed_one_passes(repo: Repo) -> None:
    _repo(repo)
    repo.write("scripts/tool.py", "x: int = 1\n")
    assert blind_spots.main(["--repo", str(repo.root), "--today", _TODAY.isoformat()]) == 1
    repo.write(".config/blind-spots/allow.toml", '[allow]\n"scripts/*" = "run by hand, never imported"\n')
    assert blind_spots.main(["--repo", str(repo.root), "--today", _TODAY.isoformat()]) == 0


def test_an_entry_with_no_reason_a_stale_entry_and_a_lapsed_entry_each_fail() -> None:
    found = {"a.py": ["pyrefly"], "b.py": ["ruff"]}
    bare = blind_spots.problems(found, {"a.py": "", "b.py": "why"}, _TODAY)
    assert any("a.py has no reason" in line for line in bare)
    stale = blind_spots.problems(found, {"a.py": "why", "b.py": "why", "gone/*": "why"}, _TODAY)
    assert any("gone/* is no longer blind" in line for line in stale)
    lapsed = blind_spots.problems(found, {"a.py": {"reason": "why", "until": date(2026, 12, 1)}, "b.py": "why"}, _TODAY)
    assert any("a.py ran out on 2026-12-01" in line for line in lapsed)


def test_a_clean_allowlist_over_the_blind_files_has_no_problem() -> None:
    assert blind_spots.problems({"a.py": ["pyrefly"]}, {"a.*": "why"}, _TODAY) == []
