"""A branch on a closed set (Enum, Literal alias, tagged union) is exhaustive, or it is a reasoned row (shelf-86fo).

pyrefly forces a branch to cover every member only when it is written as a chain or `match` the return type or `assert_never`
needs. A dispatch table, a subset literal, an `else: raise` and a chain that only has side effects compile clean: a member added to the
set is silently ignored there. The finders are `any-predictable`'s; this file is the shelf's rows. A hit is keyed `path:function:Set`
(a count when one function has several). A new site fails the gate with a hint naming the site, the set and its members.

Reason prefixes:

- `debt:` the branch should be total: give the member a property, or end the chain in `assert_never`; due by the rule's date
- `outcome:` the subset or order is the point, and the reason says why a new member does not belong in it
"""

from __future__ import annotations

from pathlib import Path

import pytest
from any_arch import plant, rows
from any_predictable import check_exhaustive, exhaustive_rule

from tests.arch_keys import DEBT_UNTIL

_ROOT = Path(__file__).resolve().parent.parent
_P = "packages"

_NAMED_VERDICTS = (
    "debt: a named subset of Verdict written out by hand; a new Verdict says nothing about which side of it it is on. A property of the "
    "member (`is_bad`, `is_quiet`) puts the answer next to the member"
)
_STATES = "debt: a state-machine guard that lists states by hand; a new State must be placed in each list, and nothing makes it"

_ROWS = {
    **rows(
        "outcome: the outcome table is keyed by Effect classes the caller may override per effect; "
        "packages/any-plan/tests/test_model.py::test_the_default_outcomes_cover_every_effect pins its keys to the members",
        f"{_P}/any-plan/src/any_plan/model.py:<module>:Effect",
    ),
    **rows(
        _NAMED_VERDICTS,
        f"{_P}/blueprint/src/blueprint/concerns/stacks/stack.py:provisional_finding:Verdict",
        f"{_P}/blueprint/src/blueprint/init.py:<module>:Verdict",
        f"{_P}/blueprint/src/blueprint/plan.py:<module>:Verdict",
        (f"{_P}/blueprint/src/blueprint/report.py:<module>:Verdict", 2),
        f"{_P}/blueprint/src/blueprint/report.py:converge_batch:Verdict",
        f"{_P}/blueprint/src/blueprint/runner.py:Run.exit_code:Verdict",
        (f"{_P}/blueprint/src/blueprint/runner.py:_row:Verdict", 2),
        f"{_P}/blueprint/src/blueprint/runner.py:_branch_aware:Verdict",
    ),
    **rows(
        _STATES,
        f"{_P}/any-proc/src/any_proc/supervise.py:Supervisor.start:State",
        (f"{_P}/any-proc/src/any_proc/supervise.py:Supervisor.supervise:State", 2),
    ),
    **rows(
        "debt: the unreadable group of Read (Torn, ForeignVersion) is a tuple at each site; a new unreadable member is not refused",
        (f"{_P}/any-json-doc/src/any_json_doc/__init__.py:Doc.update:Read", 1),
        (f"{_P}/any-json-doc/src/any_json_doc/__init__.py:Doc.need:Read", 1),
    ),
    **rows(
        "debt: one branch per provider that ends in raise; a new ProviderName fails at run time, not at type check",
        f"{_P}/anyllm/src/anyllm/select.py:build_adapter:ProviderName",
    ),
    **rows(
        "debt: one branch per tolerance that ends in raise; a new WobbleTolerance fails at run time, not at type check",
        f"{_P}/llm-wobble/src/llm_wobble/__init__.py:_apply_field:WobbleTolerance",
    ),
    **rows(
        "outcome: the list is an order (a priority, a rendering order), not a branch; a new member is placed in it on purpose",
        f"{_P}/anyllm/src/anyllm/select.py:<module>:ProviderName",
        (f"{_P}/blueprint/src/blueprint/plan.py:<module>:FixedBy", 2),
    ),
    **rows(
        "outcome: the breaker trips on the listed verdicts only, by the comment above it: a URL-level miss must not trip it",
        f"{_P}/http-fetch/src/http_fetch/fetch.py:<module>:FetchVerdict",
    ),
}

_RULE = exhaustive_rule(_ROOT, _ROWS, ("debt", "outcome"), DEBT_UNTIL)  # the debt report (`python -m any_arch`) reads this


def test_no_unlisted_branch_on_a_closed_set_and_every_row_is_live_and_reasoned() -> None:
    check_exhaustive(_ROOT, _ROWS, ("debt", "outcome"), DEBT_UNTIL)


def test_a_new_unforced_site_fails_the_gate_with_its_hint(tmp_path: Path) -> None:
    source = (
        "from enum import Enum\nclass Color(Enum):\n    RED = 1\n    GREEN = 2\n    BLUE = 3\n"
        "def f(c: Color) -> int:\n    return {Color.RED: 1, Color.GREEN: 2}[c]\n"
    )
    plant(exhaustive_rule(tmp_path), tmp_path, source)
    with pytest.raises(AssertionError, match=r"keys equal the set of members"):
        check_exhaustive(tmp_path)
