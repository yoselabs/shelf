"""`layout.exceptions-confirmed` (ADR 0042): a waiver or override counts as the owner's only when it records their yes."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run, run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ID = "layout.exceptions-confirmed"
_TODAY = date(2026, 12, 16)
_STATE = ".config/blueprint.toml"
_WAIVER = '[[tool.blueprint.waivers]]\nid = "gate.example"\nreason = "waiting on an upstream fix"\nsince = 2026-12-01\nuntil = 2027-01-15\n'
_OVERRIDE = '[[override]]\nid = "stack.example"\nreason = "disagree"\nexpires = 2027-06-01\n'
_FACT = '[[override]]\nid = "detection"\nscope = "evals"\nreason = "fixtures"\nexpires = 2027-06-01\n'


def _row(repo: Repo, *, audit: bool = True):
    runner = run_audit if audit else run
    return next((r for r in runner(repo.root, concern="layout", env=repo.env, today=_TODAY).rows if r.id == _ID), None)


def test_no_exceptions_pass(repo: Repo) -> None:
    repo.write(_STATE, "")
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.PASSING


def test_an_override_with_no_confirmation_fails_naming_it(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE)
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "override `stack.example`" in row.evidence
    assert "confirmed_on" in row.remediation


def test_a_waiver_with_no_confirmation_fails_naming_it(repo: Repo) -> None:
    repo.write(_STATE, _WAIVER)
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "waiver `gate.example`" in row.evidence


def test_an_agent_decided_override_fails_even_with_a_date(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE + 'decided_by = "agent"\nconfirmed_on = 2026-12-10\n')
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING


def test_confirmed_by_the_owner_on_a_date_passes(repo: Repo) -> None:
    repo.write(
        _STATE,
        _OVERRIDE + 'decided_by = "owner"\nconfirmed_on = 2026-12-10\n' + _WAIVER + 'decided_by = "owner"\nconfirmed_on = 2026-12-10\n',
    )
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_confirmation_dated_in_the_future_fails(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE + 'decided_by = "owner"\nconfirmed_on = 2027-01-01\n')
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING


def test_the_row_is_audit_only(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE)
    assert _row(repo, audit=False) is None


def test_a_declared_fact_needs_no_confirmation(repo: Repo) -> None:
    repo.write(_STATE, _FACT)
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_fact_beside_an_unconfirmed_override_names_only_the_override(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE + _FACT)
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "stack.example" in row.evidence
    assert "`detection`" not in row.evidence
