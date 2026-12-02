"""The linter reads a tracker issue into a Task and reports findings, each with the remedy and the fix."""

from __future__ import annotations

import pytest

from task_spec import Remedy
from task_spec.lint import lint
from task_spec.parse import parse_task

DECISION = 'D1: use X. Owner: "do it like this" (Denis, 2026-11-05, chat of the design session)'

GOOD = f"""## Why
Because it matters.

## Touches
- `src/a.py`
- `src/b.py (new)`

## Acceptance Criteria
- `pytest -q` exits 0

## Decisions
{DECISION}
"""


def issue(description: str = GOOD, labels: tuple[str, ...] = (), status: str = "open", **extra: object) -> dict[str, object]:
    return {"id": "t-1", "title": "A task", "description": description, "labels": list(labels), "status": status, **extra}


def rules_of(description: str = GOOD, labels: tuple[str, ...] = (), existing: frozenset[str] = frozenset({"src/a.py"})) -> set[str]:
    return {f.rule for f in lint(parse_task(issue(description, labels)), "repo", existing.__contains__)}


def test_a_well_formed_task_has_no_findings() -> None:
    assert rules_of() == set()


def test_the_parser_reads_sections_decisions_and_metadata() -> None:
    task = parse_task(issue(GOOD + "\n## Open questions\n- which one?\n", metadata={"trust": "owned"}))
    assert (task.why, task.touches, task.acceptance) == ("Because it matters.", ("src/a.py", "src/b.py (new)"), ("`pytest -q` exits 0",))
    assert task.decisions == (DECISION,)
    assert task.open_questions == ("which one?",)
    assert task.trust.value == "owned"
    assert parse_task(issue()).trust.value == "proposed"


@pytest.mark.parametrize(
    ("description", "rule"),
    [
        (GOOD.replace("## Why\nBecause it matters.\n\n", ""), "section-missing"),
        (GOOD.replace("## Touches\n- `src/a.py`\n- `src/b.py (new)`\n\n", ""), "section-missing"),
        (GOOD.replace("- `src/a.py`", "- `src/gone.py`"), "touches-path-missing"),
        (GOOD.replace("- `src/a.py`", "- `/Users/x/repo/src/a.py`"), "machine-local-path"),
        (GOOD.replace("`pytest -q` exits 0", "it works properly"), "acceptance-vague"),
        (GOOD.replace("`pytest -q` exits 0", "tests pass"), "acceptance-command"),
        (GOOD + "\n## Open questions\n- which one?\n", "open-questions"),
        (GOOD + "\n" + "filler line\n" * 80, "size"),
    ],
)
def test_each_rule_fires_on_its_shape(description: str, rule: str) -> None:
    assert rule in rules_of(description)


@pytest.mark.parametrize(
    "decisions",
    ["", 'D1: use X. Owner: "a" (Denis)', "D1: use X. (Denis, 2026-11-05, chat)", 'D1: use X. Owner: "a" (2026-11-05)'],
)
def test_a_decision_needs_a_quote_a_date_and_a_source(decisions: str) -> None:
    findings = lint(parse_task(issue(GOOD.replace(DECISION, decisions))), "repo", lambda _: True)
    quote = [f for f in findings if f.rule == "decision-quote"]
    assert quote
    assert quote[0].remedy is Remedy.OWNER


def test_a_park_label_on_an_open_task_is_mechanical() -> None:
    finding = next(f for f in lint(parse_task(issue(labels=("parked",))), "repo", lambda _: True) if f.rule == "park-label")
    assert finding.remedy is Remedy.MECHANICAL
    assert "defer" in finding.fix


def test_a_park_label_on_a_deferred_task_is_fine() -> None:
    assert "park-label" not in {f.rule for f in lint(parse_task(issue(labels=("parked",), status="deferred")), "repo", lambda _: True)}


def test_every_finding_names_its_fix_and_repo() -> None:
    findings = lint(parse_task(issue("no sections at all")), "shelf", lambda _: True)
    assert findings
    assert all(f.fix and f.why and f.repo == "shelf" and f.task == "t-1" for f in findings)
