"""The exhaustive-branch finders: one planted violation and one clean case per form, the hint text, and the add-a-member experiment."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import textwrap
from datetime import date
from pathlib import Path

import pytest
from any_arch import check, plant, rows
from any_arch.rule import findings

from any_predictable import check_exhaustive, exhaustive_rule, scan

_ENUM = """\
from enum import Enum
from typing import assert_never

class Verdict(Enum):
    PASS = "pass"
    FAIL = "fail"
    STALE = "stale"

"""


def _keys(tmp_path: Path, body: str, head: str = _ENUM) -> set[str]:
    """The `qualname:Set` part of every key the rule finds in `head + body`."""
    found = plant(exhaustive_rule(tmp_path), tmp_path, head + textwrap.dedent(body))
    return {key.split(":", 1)[1] for key in found}


# --- subset literals and sets ----------------------------------------------------------------------------------------


def test_membership_in_a_tuple_of_members_is_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, "def f(v: Verdict) -> bool:\n    return v in (Verdict.PASS, Verdict.FAIL)\n") == {"f:Verdict"}


def test_a_module_level_set_of_members_is_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, "DONE = frozenset({Verdict.PASS, Verdict.FAIL})\n") == {"<module>:Verdict"}


def test_one_member_and_a_property_of_the_member_are_clean(tmp_path: Path) -> None:
    body = "def f(v: Verdict) -> bool:\n    return v in (Verdict.PASS,) or v.value == 'x'\nSIZES = (1, 2, 3)\n"
    assert _keys(tmp_path, body) == set()


# --- complete chains ------------------------------------------------------------------------------------------------


_CHAIN = """\
def f(v: Verdict) -> None:
    if v is Verdict.PASS:
        print(1)
    elif v == Verdict.FAIL:
        print(2)
    elif v is Verdict.STALE:
        print(3)
"""


def test_a_complete_chain_with_no_else_is_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, _CHAIN) == {"f:Verdict"}


def test_a_chain_ending_in_assert_never_is_clean(tmp_path: Path) -> None:
    assert _keys(tmp_path, _CHAIN + "    else:\n        assert_never(v)\n") == set()


def test_a_chain_ending_in_a_deliberate_default_is_out_of_scope(tmp_path: Path) -> None:
    assert _keys(tmp_path, _CHAIN + "    else:\n        print(0)\n") == set()


def test_a_chain_missing_a_member_is_an_intentional_subset_and_clean(tmp_path: Path) -> None:
    body = "def f(v: Verdict) -> None:\n    if v is Verdict.PASS:\n        print(1)\n    elif v is Verdict.FAIL:\n        print(2)\n"
    assert _keys(tmp_path, body) == set()


def test_a_complete_chain_whose_return_type_forces_it_is_clean(tmp_path: Path) -> None:
    body = (
        "def f(v: Verdict) -> int:\n    if v is Verdict.PASS:\n        return 1\n"
        "    if v is Verdict.FAIL:\n        return 2\n    if v is Verdict.STALE:\n        return 3\n"
    )
    assert _keys(tmp_path, body) == set()


def test_a_complete_chain_ending_in_else_raise_is_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, _CHAIN + "    else:\n        raise ValueError(v)\n") == {"f:Verdict"}


# --- sibling ifs ----------------------------------------------------------------------------------------------------


_SIBLINGS = """\
def f(v: Verdict) -> None:
    if v is Verdict.PASS:
        print(1)
        return
    if v is Verdict.FAIL:
        print(2)
        return
    if v is Verdict.STALE:
        print(3)
        return
"""


def test_complete_sibling_ifs_are_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, _SIBLINGS) == {"f:Verdict"}


def test_sibling_ifs_closed_by_assert_never_are_clean(tmp_path: Path) -> None:
    assert _keys(tmp_path, _SIBLINGS + "    assert_never(v)\n") == set()


def test_sibling_ifs_closed_by_a_raise_are_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, _SIBLINGS + "    raise ValueError(v)\n") == {"f:Verdict"}


# --- match ----------------------------------------------------------------------------------------------------------


_MATCH = """\
def f(v: Verdict) -> None:
    match v:
        case Verdict.PASS:
            print(1)
        case Verdict.FAIL | Verdict.STALE:
            print(2)
"""


def test_a_complete_match_without_a_wildcard_is_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, _MATCH) == {"f:Verdict"}


def test_a_match_with_case_underscore_raise_is_found(tmp_path: Path) -> None:
    assert _keys(tmp_path, _MATCH + "        case _:\n            raise ValueError(v)\n") == {"f:Verdict"}


def test_a_match_with_case_underscore_assert_never_is_clean(tmp_path: Path) -> None:
    assert _keys(tmp_path, _MATCH + "        case _:\n            assert_never(v)\n") == set()


def test_a_match_with_a_default_arm_is_out_of_scope(tmp_path: Path) -> None:
    assert _keys(tmp_path, _MATCH + "        case _:\n            print(0)\n") == set()


def test_a_match_whose_return_type_forces_it_is_clean(tmp_path: Path) -> None:
    body = (
        "def f(v: Verdict) -> int:\n    match v:\n        case Verdict.PASS | Verdict.FAIL:\n            return 1\n"
        "        case Verdict.STALE:\n            return 2\n"
    )
    assert _keys(tmp_path, body) == set()


# --- dict dispatch tables --------------------------------------------------------------------------------------------


def test_a_dispatch_table_keyed_by_members_is_found_complete_or_not(tmp_path: Path) -> None:
    body = "A = {Verdict.PASS: 1, Verdict.FAIL: 2}\ndef f(v: Verdict) -> int:\n"
    body += "    return {Verdict.PASS: 1, Verdict.FAIL: 2, Verdict.STALE: 3}[v]\n"
    assert _keys(tmp_path, body) == {"<module>:Verdict", "f:Verdict"}


def test_a_dict_keyed_by_strings_is_clean(tmp_path: Path) -> None:
    assert _keys(tmp_path, "A = {'pass': 1, 'fail': 2}\n") == set()


# --- .value compared with a string that bypasses the enum -------------------------------------------------------------


def test_comparing_dot_value_with_a_members_string_is_found(tmp_path: Path) -> None:
    body = "def f(v: Verdict) -> bool:\n    return v.value == 'pass' or v.value in ('fail', 'stale')\n"
    assert _keys(tmp_path, body) == {"f:Verdict"}


def test_comparing_dot_value_with_an_unrelated_string_is_clean(tmp_path: Path) -> None:
    assert _keys(tmp_path, "def f(v: Verdict) -> bool:\n    return v.value == 'other'\n") == set()


# --- tagged unions of dataclasses ------------------------------------------------------------------------------------


_UNION = """\
from dataclasses import dataclass
from typing import assert_never

@dataclass(frozen=True)
class Circle:
    r: float

@dataclass(frozen=True)
class Square:
    a: float

Shape = Circle | Square

"""


def test_a_complete_isinstance_chain_over_a_union_is_found(tmp_path: Path) -> None:
    body = (
        "def area(s: Shape) -> None:\n    if isinstance(s, Circle):\n        print(1)\n    elif isinstance(s, Square):\n        print(2)\n"
    )
    assert _keys(tmp_path, body, _UNION) == {"area:Shape"}


def test_a_union_match_on_class_patterns_is_found(tmp_path: Path) -> None:
    body = "def area(s: Shape) -> None:\n    match s:\n        case Circle():\n            print(1)\n"
    body += "        case Square():\n            print(2)\n"
    assert _keys(tmp_path, body, _UNION) == {"area:Shape"}


def test_one_isinstance_guard_and_a_closed_chain_are_clean(tmp_path: Path) -> None:
    body = (
        "def g(s: Shape) -> None:\n    if isinstance(s, Circle):\n        print(1)\n"
        "def h(s: Shape) -> None:\n    if isinstance(s, Circle):\n        print(1)\n"
        "    elif isinstance(s, Square):\n        print(2)\n    else:\n        assert_never(s)\n"
    )
    assert _keys(tmp_path, body, _UNION) == set()


# --- Literal aliases, typed by the subject's annotation -----------------------------------------------------------------


def test_a_complete_chain_over_a_literal_typed_parameter_is_found(tmp_path: Path) -> None:
    head = "from typing import Literal\nMode = Literal['a', 'b']\n"
    body = "def f(m: Mode) -> None:\n    if m == 'a':\n        print(1)\n    elif m == 'b':\n        print(2)\n"
    assert _keys(tmp_path, body, head) == {"f:Mode"}


def test_comparing_an_untyped_string_is_clean(tmp_path: Path) -> None:
    head = "from typing import Literal\nMode = Literal['a', 'b']\n"
    body = "def f(m: str) -> None:\n    if m == 'a':\n        print(1)\n    elif m == 'b':\n        print(2)\n"
    assert _keys(tmp_path, body, head) == set()


# --- the set lives in another module -----------------------------------------------------------------------------------


def test_the_closed_set_is_resolved_across_modules(tmp_path: Path) -> None:
    src = tmp_path / "packages/pkg/src/pkg"
    src.mkdir(parents=True)
    (src / "kinds.py").write_text(_ENUM, encoding="utf-8")
    (src / "use.py").write_text(
        "from pkg.kinds import Verdict\ndef f(v: Verdict) -> bool:\n    return v in (Verdict.PASS, Verdict.FAIL)\n", encoding="utf-8"
    )
    assert findings(exhaustive_rule(tmp_path), tmp_path) == {"packages/pkg/src/pkg/use.py:f:Verdict": [3]}


# --- hint text, exemption path ---------------------------------------------------------------------------------------


def test_the_hint_names_the_site_the_set_and_its_members(tmp_path: Path) -> None:
    plant(exhaustive_rule(tmp_path), tmp_path, _ENUM + _CHAIN + "    else:\n        raise ValueError(v)\n")
    [finding] = scan(tmp_path)
    assert (finding.form, finding.set_name, finding.members) == ("chain", "Verdict", ("PASS", "FAIL", "STALE"))
    for part in ("packages/pkg/src/pkg/mod.py", "f", "Verdict", "PASS, FAIL, STALE", "assert_never", "reason and a date"):
        assert part in finding.hint


def test_the_dict_hint_asks_for_keys_equal_to_the_members(tmp_path: Path) -> None:
    plant(exhaustive_rule(tmp_path), tmp_path, _ENUM + "T = {Verdict.PASS: 1, Verdict.FAIL: 2}\n")
    [finding] = scan(tmp_path)
    assert "keys equal the set of members" in finding.hint


def test_a_row_with_a_reason_and_a_date_exempts_a_site_and_a_new_one_fails(tmp_path: Path) -> None:
    key = "packages/pkg/src/pkg/mod.py:f:Verdict"
    table = rows("outcome: the PASS/FAIL split is the whole contract here", key, until=date(2027, 1, 1))
    plant(exhaustive_rule(tmp_path, table), tmp_path, _ENUM + "def f(v: Verdict) -> bool:\n    return v in (Verdict.PASS, Verdict.FAIL)\n")
    check(exhaustive_rule(tmp_path, table), tmp_path, today=date(2026, 12, 2))
    (tmp_path / "packages/pkg/src/pkg/other.py").write_text(
        "from pkg.mod import Verdict\ndef g(v: Verdict):\n    return v in (Verdict.PASS, Verdict.FAIL)\n", encoding="utf-8"
    )
    with pytest.raises(AssertionError, match=r"new: packages/pkg/src/pkg/other.py:g:Verdict"):
        check(exhaustive_rule(tmp_path, table), tmp_path, today=date(2026, 12, 2))


def test_a_new_finding_fails_with_its_own_hint_in_the_message(tmp_path: Path) -> None:
    plant(exhaustive_rule(tmp_path), tmp_path, _ENUM + "T = {Verdict.PASS: 1, Verdict.FAIL: 2}\n")
    with pytest.raises(AssertionError) as caught:
        check_exhaustive(tmp_path)
    assert "members: PASS, FAIL, STALE" in str(caught.value)


# --- the add-a-member experiment --------------------------------------------------------------------------------------

_FIXTURE = """\
from enum import Enum
from typing import assert_never


class Verdict(Enum):
    PASS = "pass"
    FAIL = "fail"
{extra}

def forced_chain(v: Verdict) -> int:
    if v is Verdict.PASS:
        return 1
    if v is Verdict.FAIL:
        return 2

def forced_match(v: Verdict) -> int:
    match v:
        case Verdict.PASS:
            return 1
        case Verdict.FAIL:
            return 2

def forced_assert_never(v: Verdict) -> int:
    if v is Verdict.PASS:
        return 1
    elif v is Verdict.FAIL:
        return 2
    else:
        assert_never(v)


def unforced_else_raise(v: Verdict) -> int:
    if v is Verdict.PASS:
        return 1
    elif v is Verdict.FAIL:
        return 2
    else:
        raise ValueError(v)


def unforced_statement_chain(v: Verdict) -> None:
    if v is Verdict.PASS:
        print(1)
    elif v is Verdict.FAIL:
        print(2)


def unforced_subset(v: Verdict) -> bool:
    return v in (Verdict.PASS, Verdict.FAIL)


UNFORCED_TABLE = {{Verdict.PASS: 1, Verdict.FAIL: 2}}
"""

_FORCED = {"forced_chain", "forced_match", "forced_assert_never"}
_UNFORCED = {"unforced_else_raise", "unforced_statement_chain", "unforced_subset", "<module>"}


def _fixture(*, with_stale: bool) -> str:
    extra = '    STALE = "stale"' if with_stale else ""
    return _FIXTURE.format(extra=extra)


def _pyrefly_functions(directory: Path, source: str) -> set[str]:
    """The functions pyrefly (strict) reports an error in, by the line of the error."""
    (directory / "pyproject.toml").write_text('[tool.pyrefly]\npreset = "strict"\n', encoding="utf-8")
    module = directory / "mod.py"
    module.write_text(source, encoding="utf-8")
    pyrefly = Path(sys.executable).parent / "pyrefly"
    run = subprocess.run(
        [str(pyrefly), "check", str(module), "--output-format", "json"], capture_output=True, text=True, check=False, cwd=directory
    )
    errors = json.loads(run.stdout)["errors"]
    spans = [(n.name, n.lineno, n.end_lineno or n.lineno) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef)]
    return {name for e in errors for name, start, end in spans if start <= e["line"] <= end}


def test_adding_a_member_pyrefly_reports_the_forced_sites_and_the_rule_the_unforced(tmp_path: Path) -> None:
    before, after = tmp_path / "before", tmp_path / "after"
    before.mkdir()
    after.mkdir()
    assert _pyrefly_functions(before, _fixture(with_stale=False)) == set()
    assert _pyrefly_functions(after, _fixture(with_stale=True)) == _FORCED

    # The rule runs in the gate before the member exists, when each unforced chain is complete; pyrefly speaks after.
    root = tmp_path / "repo"
    plant(exhaustive_rule(root), root, _fixture(with_stale=False))
    reported = {key.split(":")[1] for key in findings(exhaustive_rule(root), root)}
    assert reported == _UNFORCED
    assert reported.isdisjoint(_FORCED)
    # Once the member is in, a chain no longer tests every member: it drops out (a baselined row goes stale and fails).
    # A literal or a table stays.
    grown = tmp_path / "grown"
    plant(exhaustive_rule(grown), grown, _fixture(with_stale=True))
    assert {key.split(":")[1] for key in findings(exhaustive_rule(grown), grown)} == {"unforced_subset", "<module>"}
