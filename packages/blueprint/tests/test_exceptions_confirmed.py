"""`layout.exceptions-confirmed` (ADR 0042): a waiver or override counts as the owner's only when it records their yes."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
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


def test_the_row_fails_the_per_commit_gate(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE)
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.FAILING


@pytest.mark.parametrize("own_excuse", ["override", "waiver"])
def test_the_row_cannot_excuse_itself(repo: Repo, own_excuse: str) -> None:
    signed = 'decided_by = "owner"\nconfirmed_on = 2026-12-10\n'
    excuse = {
        "override": f'[[override]]\nid = "{_ID}"\nreason = "quiet"\nexpires = 2027-06-01\n',
        "waiver": f'[[tool.blueprint.waivers]]\nid = "{_ID}"\nreason = "quiet"\nsince = 2026-12-01\nuntil = 2027-01-15\n',
    }[own_excuse]
    repo.write(_STATE, _OVERRIDE + excuse + signed)
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.FAILING, row.evidence


@pytest.mark.parametrize("plugin", ["layout", "gate", "stacks"])
def test_no_plugin_switch_removes_the_row(repo: Repo, plugin: str) -> None:
    repo.write(_STATE, f"[plugins]\n{plugin} = false\n")
    rows = {r.id: r for r in run(repo.root, env=repo.env, today=_TODAY).rows}
    assert rows[_ID].verdict is Verdict.FAILING
    assert f"plugin-off:{plugin}" in rows[_ID].evidence
    assert run(repo.root, env=repo.env, today=_TODAY).exit_code == 1


def _approval(rule: str, file: str) -> str:
    return f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\nreason = "agreed"\ndecided_by = "owner"\nconfirmed_on = 2026-12-10\n'


def test_a_plugin_switched_off_with_the_owners_yes_passes(repo: Repo) -> None:
    repo.write(_STATE, "[plugins]\nbeads = false\n" + _approval("plugin-off:beads", _STATE))
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_switching_on_a_plugin_needs_no_yes(repo: Repo) -> None:
    repo.write(_STATE, "[plugins]\nbeads = true\n")
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_each_preset_self_excuse_needs_its_own_yes(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n[tool.shelf-preset]\nruff-ignore-extra = ["S101", "E501"]\n')
    repo.write(_STATE, _approval("preset:ruff-ignore-extra:S101", "pyproject.toml"))
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "preset:ruff-ignore-extra:E501" in row.evidence
    assert "S101" not in row.evidence


@pytest.mark.parametrize(
    ("entry", "verdict"),
    [
        ('"gen/*" = "generated"\n', Verdict.FAILING),
        ('"gen/*" = { reason = "generated", decided_by = "agent", confirmed_on = 2026-12-10 }\n', Verdict.FAILING),
        ('"gen/*" = { reason = "generated", decided_by = "owner" }\n', Verdict.FAILING),
        ('"gen/*" = { reason = "generated", decided_by = "owner", confirmed_on = 2026-12-10 }\n', Verdict.PASSING),
    ],
)
def test_a_hidden_files_entry_needs_the_owners_yes(repo: Repo, entry: str, verdict: Verdict) -> None:
    repo.write(".config/hidden-files/allow.toml", "[allow]\n" + entry)
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is verdict, row.evidence


def test_the_fix_says_an_agent_never_writes_the_yes(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE)
    row = _row(repo, audit=False)
    assert row is not None
    assert "never writes" in row.remediation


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
