"""The one-line summary names what did not run and why, in the bare report and in the gate's brief line."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from blueprint import report, status, tally
from blueprint.model import REGISTRY, Finding, FixedBy, Profile, Verdict, check, failing, not_checked, passing
from blueprint.runner import Row, Run, run

if TYPE_CHECKING:
    from collections.abc import Iterator

    from blueprint.testing import Repo


@pytest.fixture
def scratch_concern() -> Iterator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


@pytest.fixture
def mixed(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.ok", "passes")
    def _ok(_ctx: object) -> Finding:
        return passing("fine")

    @check("scratch.red", "red but excused")
    def _red(_ctx: object) -> Finding:
        return failing("red", "nothing")

    @check("scratch.gap", "no standard yet")
    def _gap(_ctx: object) -> Finding:
        return not_checked("no profile", blueprint_gap=True)

    @check("scratch.blind", "cannot look")
    def _blind(_ctx: object) -> Finding:
        return not_checked("tool missing")

    @check("scratch.slow", "audit only", audit_only=True)
    def _slow(_ctx: object) -> Finding:
        return failing("red under audit", "fix")

    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "scratch.red"\ncode = "not-applicable"\nreason = "by design"\nexpires = 2099-01-01\n',
    )


def test_the_line_splits_not_run_by_cause(repo: Repo, mixed: None) -> None:
    result = run(repo.root, concern="scratch", env=repo.env)
    assert tally.line(result) == "1 pass, 0 fail, 4 not run (1 audit-only, 1 no standard, 1 could not check, 1 override)"


def test_the_bare_report_and_the_brief_line_use_the_same_words(repo: Repo, mixed: None) -> None:
    result = run(repo.root, concern="scratch", env=repo.env)
    line = tally.line(result)
    assert f"Not run: {line}" in status.text(status.build(repo.root, repo.env, result))
    assert report.gate(result).splitlines()[-1].startswith(f"blueprint: {line} (set ")


def test_a_clean_run_names_no_causes(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.ok", "passes")
    def _ok(_ctx: object) -> Finding:
        return passing("fine")

    assert tally.line(run(repo.root, concern="scratch", env=repo.env)) == "1 pass, 0 fail, 0 not run"


def test_machine_rows_are_counted_apart_from_the_repo(repo: Repo, scratch_concern: None) -> None:
    @check("scratch.ok", "passes")
    def _ok(_ctx: object) -> Finding:
        return passing("fine")

    @check("stack.pytest-temp-base", "this machine's temp dir")
    def _machine_red(_ctx: object) -> Finding:
        return failing("200000 files", "clear it")

    @check("stack.tools-installed", "this machine's tools")
    def _machine_ok(_ctx: object) -> Finding:
        return passing("fine")

    result = run(repo.root, env=repo.env)
    ids = {"scratch.ok", "stack.pytest-temp-base", "stack.tools-installed"}
    ours = tuple(r for r in result.rows if r.id in ids)
    assert len(ours) == 3
    line = tally.line(replace(result, rows=ours, skipped_audit=0))
    assert line == "1 pass, 0 fail, 0 not run; this machine, not counted above: 1 pass, 1 fail"


def _machine_row(row_id: str, fixed_by: FixedBy, verdict: Verdict = Verdict.FAILING) -> Row:
    return Row(row_id, "machine", "s", verdict, True, False, "e", "", fixed_by)


@pytest.mark.parametrize(
    ("row_id", "fixed_by", "code"),
    [
        ("gate.clean-clone", FixedBy.OWNER, 0),  # over budget: the box's load, no repo change fixes it
        ("gate.clean-clone", FixedBy.AGENT, 1),  # a fresh clone that fails the gate: a repo change fixes it
        ("stack.pytest-temp-base", FixedBy.AGENT, 0),  # this machine's temp dir
        ("stack.tools-installed", FixedBy.AGENT, 1),  # a missing tool: `blueprint apply` fixes it
    ],
)
def test_a_machine_row_fails_the_exit_code_only_when_a_repo_change_or_apply_fixes_it(row_id: str, fixed_by: FixedBy, code: int) -> None:
    run_ = Run(Profile("application", (), (), (), None), "h", (_machine_row(row_id, fixed_by),), ())
    assert run_.exit_code == code
    assert tally.fails_exit(run_.rows[0]) is bool(code)


def test_a_notice_only_machine_row_leaves_the_state_current(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    row = _machine_row("stack.pytest-temp-base", FixedBy.AGENT)
    found = status.build(repo.root, repo.env, Run(Profile("application", (), (), (), None), "h", (row,), ()))
    assert found.state != "failing"
