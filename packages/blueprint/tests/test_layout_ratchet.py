"""`layout.service-structure` numbers (ADR 0043) are a shrink-only ratchet: oversize is frozen in `.config/ratchets.json`."""

from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

from blueprint import ratchet
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.testing import run_cli
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.service-structure"
_RECORDS = st.dictionaries(st.text(max_size=8), st.integers(min_value=0, max_value=900)).map(json.dumps)


def _service(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")


def _record(repo: Repo, **numbers: int) -> None:
    keys = {key.replace("__", "/").replace("_dot_", ".").replace("_slash", "/"): n for key, n in numbers.items()}
    repo.write(ratchet.RECORD, json.dumps({_ROW: keys}))


def _row(repo: Repo):
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 22)).rows}[_ROW]


def _lock(repo: Repo) -> tuple[int, str]:
    done = run_cli(["gate", "ratchet", "--repo", str(repo.root), "--lock"])
    return done.returncode, done.stdout


def test_an_oversize_file_at_its_recorded_number_passes_and_one_line_more_fails(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/big.py", "x = 1\n" * 900)
    _record(repo, src__app__big_dot_py=900)
    assert _row(repo).verdict is Verdict.PASSING
    repo.write("src/app/big.py", "x = 1\n" * 901)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/big.py is 901 lines, over 800" in row.evidence
    assert "frozen at 900" in row.evidence


def test_a_shrunk_oversize_file_passes_and_lock_lowers_the_record(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/big.py", "x = 1\n" * 850)
    _record(repo, src__app__big_dot_py=900)
    assert _row(repo).verdict is Verdict.PASSING
    assert _lock(repo)[0] == 0
    assert json.loads((repo.root / ratchet.RECORD).read_text())[_ROW] == {"src/app/big.py": 850}


def test_a_new_oversize_file_fails_beside_a_frozen_one(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/big.py", "x = 1\n" * 900)
    repo.write("src/app/other.py", "x = 1\n" * 801)
    _record(repo, src__app__big_dot_py=900)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/other.py is 801 lines" in row.evidence
    assert "big.py" not in row.evidence


def test_a_folder_over_the_cap_is_frozen_at_its_count_and_cannot_grow(repo: Repo) -> None:
    _service(repo)
    for i in range(26):
        repo.write(f"src/app/m{i}.py", "")  # 27 with __init__
    _record(repo, src__app_slash=27)
    assert _row(repo).verdict is Verdict.PASSING
    repo.write("src/app/m26.py", "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "src/app/ holds 28 files" in row.evidence


def test_with_no_record_an_oversize_file_fails_as_before(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/big.py", "x = 1\n" * 801)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert row.evidence.count("big.py") == 1
    assert "frozen" not in row.evidence


def test_lock_writes_the_layout_baseline_and_keeps_it_beside_a_declared_ratchet(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/big.py", "x = 1\n" * 850)
    code, out = _lock(repo)
    assert code == 0, out
    assert json.loads((repo.root / ratchet.RECORD).read_text())[_ROW] == {"src/app/big.py": 850}
    assert _row(repo).verdict is Verdict.PASSING
    code, out = _lock(repo)
    assert json.loads((repo.root / ratchet.RECORD).read_text())[_ROW] == {"src/app/big.py": 850}, out


def test_a_repo_with_nothing_oversize_writes_no_record_and_the_gate_row_stays_quiet(repo: Repo) -> None:
    _service(repo)
    code, out = _lock(repo)
    assert code == 0
    assert "no [[ratchet]] declared" in out
    assert not (repo.root / ratchet.RECORD).exists()


def test_the_ratchet_gate_does_not_fail_a_repo_for_its_frozen_layout_record(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/big.py", "x = 1\n" * 850)
    _record(repo, src__app__big_dot_py=850)
    done = run_cli(["gate", "ratchet", "--repo", str(repo.root)])
    assert done.returncode == 0, done.stdout


def test_the_500_line_notice_is_unchanged(repo: Repo) -> None:
    _service(repo)
    repo.write("src/app/long.py", "x = 1\n" * 678)
    row = _row(repo)
    assert row.verdict is Verdict.PASSING


@settings(derandomize=True, max_examples=60, deadline=None)
@given(st.one_of(st.none(), st.text(max_size=80), _RECORDS))
def test_a_record_read_is_numbers_or_unreadable_never_a_raise(text: str | None) -> None:
    got = ratchet.read_record(text)
    assert isinstance(got, ratchet.Unreadable) or all(isinstance(v, int | dict) for v in got.values())
