"""A ratchet that is an adoption baseline is a dated, owner-confirmed exception (shelf-nbmm.134, ADR 0042); a plain ratchet is strict."""

from __future__ import annotations

import json
import sys
from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.ratchets"
TODAY = date(2026, 12, 18)
_READ = "import pathlib;print(pathlib.Path('measure.json').read_text())"
_FULL = 'baseline = true\nuntil = 2027-02-01\ndecided_by = "owner"\nconfirmed_on = 2026-12-18\n'


def _declare(repo: Repo, extra: str) -> None:
    repo.write(".config/blueprint.toml", f'[[ratchet]]\nname = "ruff"\ncommand = {json.dumps([sys.executable, "-c", _READ])}\n{extra}')
    repo.write("measure.json", "5")
    repo.write(".config/ratchets.json", '{"ruff": 5}')


def _row(repo: Repo) -> tuple[Verdict, str]:
    got = {r.id: r for r in run(repo.root, concern="gate", env=repo.env, today=TODAY).rows}[ROW]
    return got.verdict, f"{got.evidence} {got.remediation}"


def test_a_plain_ratchet_needs_nothing(repo: Repo) -> None:
    _declare(repo, "")
    assert _row(repo)[0] is Verdict.PASSING


def test_a_confirmed_dated_baseline_passes(repo: Repo) -> None:
    _declare(repo, _FULL)
    assert _row(repo)[0] is Verdict.PASSING


def test_a_baseline_without_until_fails_naming_it(repo: Repo) -> None:
    _declare(repo, 'baseline = true\ndecided_by = "owner"\nconfirmed_on = 2026-12-18\n')
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ruff" in text
    assert "until" in text


def test_a_baseline_without_the_owners_yes_fails_naming_each_missing_field(repo: Repo) -> None:
    _declare(repo, "baseline = true\nuntil = 2027-02-01\n")
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "decided_by" in text
    assert "confirmed_on" in text


def test_an_expired_baseline_fails(repo: Repo) -> None:
    _declare(repo, _FULL.replace("2027-02-01", "2026-12-17"))
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "expired 2026-12-17" in text


def test_a_baseline_expiring_today_still_holds(repo: Repo) -> None:
    _declare(repo, _FULL.replace("2027-02-01", "2026-12-18"))
    assert _row(repo)[0] is Verdict.PASSING


def test_a_baseline_confirmed_in_the_future_fails(repo: Repo) -> None:
    _declare(repo, _FULL.replace("confirmed_on = 2026-12-18", "confirmed_on = 2026-12-19"))
    assert _row(repo)[0] is Verdict.FAILING


def test_the_check_runs_without_a_measure(repo: Repo) -> None:
    _declare(repo, "baseline = true\n")
    repo.write("measure.json", "not json")
    assert "until" in _row(repo)[1]
