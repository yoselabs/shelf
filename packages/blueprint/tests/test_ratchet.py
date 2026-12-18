"""Ratchets (shelf-nbmm.108): `[[ratchet]]` numbers only shrink; `gate.ratchets` fails growth, `blueprint gate ratchet --lock` lowers."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

import pytest
from blueprint import ratchet
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.ratchets"
_READ = "import pathlib;print(pathlib.Path('measure.json').read_text())"


def _declare(repo: Repo, *names: str) -> None:
    command = json.dumps([sys.executable, "-c", _READ])
    repo.write(".config/blueprint.toml", "".join(f'[[ratchet]]\nname = "{n}"\ncommand = {command}\n' for n in names))


def _measure(repo: Repo, value: object) -> None:
    repo.write("measure.json", json.dumps(value))


def _row(repo: Repo) -> tuple[Verdict, str]:
    got = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return got.verdict, f"{got.evidence} {got.remediation}"


def _gate(repo: Repo, *args: str) -> tuple[int, str]:
    done = run_cli(["gate", "ratchet", "--repo", str(repo.root), *args])
    return done.returncode, done.stdout


def _record(repo: Repo) -> object:
    return json.loads((repo.root / ratchet.RECORD).read_text())


@pytest.mark.parametrize(
    ("output", "want"),
    [
        ("1142\n", 1142),
        ("[1, 2, 3]", 3),
        ('{"errors": [1, 2], "a.py": 3}', {"errors": 2, "a.py": 3}),
        ("-1", None),
        ("true", None),
        ("many", None),
        ('{"a.py": "x"}', None),
    ],
)
def test_a_command_prints_a_number_a_list_or_numbers_by_key(output: str, want: object) -> None:
    got = ratchet.parse(output)
    assert (None if isinstance(got, ratchet.Unreadable) else got) == want


def test_no_ratchet_declared_is_not_applicable(repo: Repo) -> None:
    assert _row(repo)[0] is Verdict.NOT_APPLICABLE
    assert _gate(repo)[0] == 0


def test_an_unrecorded_ratchet_fails_until_locked_then_passes(repo: Repo) -> None:
    _declare(repo, "ruff")
    _measure(repo, [1] * 5)
    assert _row(repo)[0] is Verdict.FAILING
    assert _gate(repo)[0] == 1
    code, out = _gate(repo, "--lock")
    assert code == 0
    assert "ruff: baseline 5" in out
    assert _record(repo) == {"ruff": 5}
    assert _row(repo)[0] is Verdict.PASSING
    assert _gate(repo)[0] == 0


def test_growth_fails_the_row_and_the_step_naming_old_and_new(repo: Repo) -> None:
    _declare(repo, "ruff")
    _measure(repo, 1142)
    _gate(repo, "--lock")
    _measure(repo, 1150)
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ruff (.config/ratchets.json): 1150 > 1142 (+8)" in text
    code, out = _gate(repo)
    assert code == 1
    assert "1150 > 1142" in out


def test_lock_lowers_and_never_raises(repo: Repo) -> None:
    _declare(repo, "ruff")
    _measure(repo, 10)
    _gate(repo, "--lock")
    _measure(repo, 7)
    verdict, text = _row(repo)
    assert verdict is Verdict.PASSING
    assert "locked lower" in text
    assert _gate(repo, "--lock")[0] == 0
    assert _record(repo) == {"ruff": 7}
    _measure(repo, 9)
    code, _ = _gate(repo, "--lock")
    assert code == 1
    assert _record(repo) == {"ruff": 7}


def test_by_key_a_new_offender_fails_and_a_cleaned_key_is_dropped_on_lock(repo: Repo) -> None:
    _declare(repo, "size")
    _measure(repo, {"a.py": 500, "b.py": 450})
    _gate(repo, "--lock")
    _measure(repo, {"a.py": 500, "b.py": 450, "c.py": 410})
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "size[c.py] (.config/ratchets.json): 410 > 0 (+410)" in text
    assert "a.py" not in text
    _measure(repo, {"a.py": 480})
    _gate(repo, "--lock")
    assert _record(repo) == {"size": {"a.py": 480}}


def test_a_ratchet_that_is_no_longer_declared_leaves_the_record_on_lock(repo: Repo) -> None:
    _declare(repo, "ruff", "pyrefly")
    _measure(repo, 3)
    _gate(repo, "--lock")
    _declare(repo, "ruff")
    assert "pyrefly: dropped" in _gate(repo, "--lock")[1]
    assert _record(repo) == {"ruff": 3}


def test_a_command_that_prints_no_number_fails_the_row(repo: Repo) -> None:
    _declare(repo, "ruff")
    repo.write("measure.json", "not json")
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ruff: command" in text


def test_a_broken_record_fails_the_row(repo: Repo) -> None:
    _declare(repo, "ruff")
    _measure(repo, 1)
    repo.write(ratchet.RECORD, '{"ruff": "many"}')
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert ratchet.RECORD in text
