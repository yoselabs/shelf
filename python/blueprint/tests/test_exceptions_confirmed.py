from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run, run_audit
from blueprint.testing import run_exception_cli

if TYPE_CHECKING:
    from blueprint.tally import Row
    from blueprint.testing import Repo

_ID = "layout.exceptions-confirmed"
_TODAY = date(2026, 12, 16)
_STATE = ".config/blueprint.toml"
_WAIVER = '[[tool.blueprint.waivers]]\nid = "gate.example"\nreason = "waiting on an upstream fix"\nsince = 2026-12-01\nuntil = 2027-01-15\n'
_OVERRIDE = '[[override]]\nid = "stack.example"\nreason = "disagree"\nexpires = 2027-06-01\n'
_FACT = '[[override]]\nid = "detection"\nscope = "evals"\nreason = "fixtures"\nexpires = 2027-06-01\n'


_SIGNED = 'decided_by = "owner"\nconfirmed_on = 2026-12-10\n'


def _publish(repo: Repo) -> None:
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")


def _land(repo: Repo, state: str) -> None:
    repo.write(_STATE, state)
    _publish(repo)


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
    assert "blueprint exception yes" in row.remediation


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
    _land(repo, _OVERRIDE + _SIGNED + _WAIVER + _SIGNED)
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
    _land(repo, "[plugins]\nbeads = false\n" + _approval("plugin-off:beads", _STATE))
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_switching_on_a_plugin_needs_no_yes(repo: Repo) -> None:
    repo.write(_STATE, "[plugins]\nbeads = true\n")
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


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
    _publish(repo)
    row = _row(repo, audit=False)
    assert row is not None
    assert row.verdict is verdict, row.evidence


def test_the_fix_says_an_agent_records_only_the_owners_actual_words(repo: Repo) -> None:
    repo.write(_STATE, _OVERRIDE)
    row = _row(repo, audit=False)
    assert row is not None
    assert "record only what they actually said" in row.remediation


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


def _judged(repo: Repo) -> Row:
    row = _row(repo, audit=False)
    assert row is not None
    return row


def _ids(evidence: str) -> str:
    found: list[str] = re.findall(r"yes-id ([0-9a-f]{12})", evidence)
    return ",".join(found)


def _counted(count: int) -> str:
    return _approval("broad-except", "a.py") + f"count = {count}\n"


@pytest.mark.parametrize("state", ["in-the-tree", "committed"])
def test_a_yes_the_default_branch_does_not_hold_fails_and_says_who_can_accept_it(repo: Repo, state: str) -> None:
    _land(repo, "")
    repo.write(_STATE, _OVERRIDE + _SIGNED)
    if state == "committed":
        repo.commit()
    row = _judged(repo)
    assert row.verdict is Verdict.FAILING
    assert "override `stack.example`" in row.evidence
    assert _ids(row.evidence)
    assert "blueprint exception yes" in row.remediation


def test_the_owner_accepts_one_record_as_it_reads(repo: Repo) -> None:
    _land(repo, "")
    repo.write(_STATE, _counted(1) + 'said = "yes to one occurrence"\n')
    assert _judged(repo).verdict is Verdict.FAILING
    listed = run_exception_cli(repo.root, ["list"], _TODAY)
    record = re.search(r"\b[0-9a-f]{12}\b", listed.stdout)
    assert record is not None
    result = run_exception_cli(repo.root, ["yes", record[0], "--said", "yes to one occurrence"], _TODAY)
    assert result.returncode == 0, result.stderr
    accepted = _row(repo, audit=False)
    assert accepted is not None
    assert accepted.verdict is Verdict.PASSING, accepted.evidence
    confirmed = (repo.root / _STATE).read_text()
    _publish(repo)
    repo.write(_STATE, confirmed.replace("count = 1", "count = 9"))
    widened = _row(repo, audit=False)
    assert widened is not None
    assert widened.verdict is Verdict.FAILING


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (_counted(1), _counted(2)),
        (_counted(1), _counted(1) + _counted(1)),
        (_OVERRIDE + _SIGNED, _OVERRIDE.replace("2027-06-01", "2029-06-01") + _SIGNED),
        (_OVERRIDE + _SIGNED, _OVERRIDE.replace("expires = 2027-06-01", 'adr = "0001"') + _SIGNED),
        (_OVERRIDE + _SIGNED, _OVERRIDE + 'scope = "src"\n' + _SIGNED),
        (_OVERRIDE, _OVERRIDE + _SIGNED),
        (_approval("broad-except", "a.py"), _counted(1)),
    ],
    ids=["count", "second-record", "later-expiry", "no-expiry", "other-scope", "draft-signed", "count-added"],
)
def test_a_wider_yes_fails(repo: Repo, before: str, after: str) -> None:
    _land(repo, before)
    repo.write(_STATE, after)
    row = _judged(repo)
    assert "yes-id" in row.evidence, row.evidence


@pytest.mark.parametrize(
    "after",
    [
        "",
        _counted(1),
        _counted(1).replace("agreed", "reworded") + _OVERRIDE.replace("2027-06-01", "2027-01-01") + _SIGNED,
    ],
    ids=["removed", "lower-count", "reworded-and-sooner"],
)
def test_a_narrower_yes_needs_no_one(repo: Repo, after: str) -> None:
    _land(repo, _counted(2) + _OVERRIDE + _SIGNED)
    repo.write(_STATE, after)
    row = _judged(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_waiver_moved_out_of_the_manifest_is_the_same_yes(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n\n' + _WAIVER + _SIGNED)
    _publish(repo)
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n')
    repo.write(_STATE, _WAIVER + _SIGNED)
    row = _judged(repo)
    assert "yes-id" not in row.evidence, row.evidence


def test_an_approved_file_that_is_renamed_keeps_its_yes(repo: Repo) -> None:
    repo.write("a.py", "value = 1\n" * 20)
    _land(repo, _counted(1))
    repo.git("mv", "a.py", "b.py")
    repo.write(_STATE, _counted(1).replace('file = "a.py"', 'file = "b.py"'))
    row = _judged(repo)
    assert "yes-id" not in row.evidence, row.evidence


@pytest.mark.parametrize("widened", [False, True])
def test_an_approved_scope_that_is_moved_keeps_its_yes(repo: Repo, *, widened: bool) -> None:
    repo.write("evals/a.py", "value = 1\n" * 20)
    _land(repo, _FACT + _SIGNED)
    repo.git("mv", "evals", "fixtures")
    if widened:
        repo.write("fixtures/b.py", "new = 2\n")
    repo.write(_STATE, (_FACT + _SIGNED).replace('scope = "evals"', 'scope = "fixtures"'))
    row = _judged(repo)
    assert ("yes-id" in row.evidence) is widened, row.evidence


def test_a_yes_that_reached_the_default_branch_after_the_fork_counts(repo: Repo) -> None:
    _land(repo, "")
    repo.git("checkout", "-qb", "work")
    repo.git("checkout", "-q", "main")
    _land(repo, _counted(1))
    repo.git("checkout", "-q", "work")
    repo.write(_STATE, _counted(1))
    row = _judged(repo)
    assert row.verdict is Verdict.PASSING, row.evidence


def test_without_a_default_branch_the_last_commit_is_the_base(repo: Repo) -> None:
    repo.write(_STATE, _counted(1))
    assert "yes-id" in _judged(repo).evidence
    repo.commit()
    row = _judged(repo)
    assert row.verdict is Verdict.PASSING, row.evidence
