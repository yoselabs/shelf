"""A ratchet that is an adoption baseline is a declared fact, not an exception (ADR 0042, 2026-12-22): an agent may write it."""

from __future__ import annotations

import json
import sys
from datetime import date
from typing import TYPE_CHECKING

from blueprint import config, ratchet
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


def test_a_baseline_needs_no_owner_fields_no_until_and_never_expires(repo: Repo) -> None:
    _declare(repo, "baseline = true\n")
    assert _row(repo)[0] is Verdict.PASSING
    _declare(repo, _FULL.replace("2027-02-01", "2020-01-01"))
    assert _row(repo)[0] is Verdict.PASSING


def test_a_baseline_is_still_checked_for_growth(repo: Repo) -> None:
    _declare(repo, "baseline = true\n")
    repo.write("measure.json", "6")
    verdict, text = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ruff" in text


def _cli(repo: Repo, *, lock_it: bool) -> tuple[int, str]:
    code, lines = ratchet.command(repo.root, config.state(repo.root)[0].ratchets, repo.env, lock_it=lock_it)
    return code, "\n".join(lines)


def test_the_cli_runs_a_bare_baseline_and_an_expired_one_and_locks_it(repo: Repo) -> None:
    _declare(repo, "baseline = true\n")
    assert _cli(repo, lock_it=False)[0] == 0
    _declare(repo, _FULL.replace("2027-02-01", "2020-01-01"))
    repo.write(".config/ratchets.json", "{}")
    assert _cli(repo, lock_it=True)[0] == 0
    assert (repo.root / ".config/ratchets.json").read_text() != "{}"
