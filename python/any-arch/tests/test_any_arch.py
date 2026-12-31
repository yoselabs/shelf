from __future__ import annotations

import ast
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest

from any_arch import Row, Rule, check, debt, debt_text, plant, rows
from any_arch.__main__ import main
from any_arch.rule import findings
from any_arch.source import sources

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from any_arch import Hit, Source


def _prints(source: Source) -> Iterable[Hit]:
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
            yield source.package, node.lineno


def _rule(table: dict[str, Row], kinds: tuple[str, ...] = ()) -> Rule:
    return Rule("prints", "use the log", _prints, table, kinds)


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if rel.startswith("packages/"):
        (root / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
        (root / "packages" / rel.split("/")[1] / "pyproject.toml").write_text('[project]\nname = "fixture"\n')
    return path


def test_findings_groups_the_lines_of_each_key(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\nx = 1\nprint(2)\n")
    _write(tmp_path, "packages/b/src/b/m.py", "print(3)\n")
    assert findings(_rule({}), tmp_path) == {"a": [1, 3], "b": [1]}


@pytest.mark.parametrize("prefix", ["components/", ""])
def test_member_scopes_follow_the_workspace_and_exclude_non_members(tmp_path: Path, prefix: str) -> None:
    (tmp_path / "pyproject.toml").write_text(f'[tool.uv.workspace]\nmembers=["{prefix}*"]\nexclude=["{prefix}ignored"]\n')
    for name in ("member", "ignored"):
        directory = tmp_path / prefix / name
        (directory / "src" / name).mkdir(parents=True)
        (directory / "pyproject.toml").write_text(f'[project]\nname="{name}"\n')
        (directory / "src" / name / "m.py").write_text("print(1)\n")
    assert findings(_rule({}), tmp_path) == {"member": [1]}


def test_a_file_outside_the_scope_is_not_scanned(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/tests/test_m.py", "print(1)\n")
    assert findings(_rule({}), tmp_path) == {}


def test_scope_may_name_other_trees_and_a_file_outside_packages_has_no_package(tmp_path: Path) -> None:
    _write(tmp_path, "tools/t.py", "print(1)\n")
    wide = Rule("prints", "fix", _prints, {}, scope=("tools/*.py",))
    assert findings(wide, tmp_path) == {"": [1]}


def test_a_file_is_parsed_once_and_again_after_it_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _write(tmp_path, "packages/a/src/a/m.py", "x = 1\n")
    parse = Mock(wraps=ast.parse)
    monkeypatch.setattr(ast, "parse", parse)
    scope = ("packages/*/src/**/*.py",)
    first = sources(tmp_path, scope)[0].tree
    assert sources(tmp_path, scope)[0].tree is first
    assert sources(tmp_path, ("{member}/src/**/*.py",))[0].tree is first
    assert parse.call_count == 1
    path.write_text("x = 22\n", encoding="utf-8")
    assert sources(tmp_path, scope)[0].tree is not first
    assert parse.call_count == 2


def _as_method(spy: Mock) -> Callable[[Path, Path], bool]:
    def method(path: Path, other: Path) -> bool:
        return bool(spy(path, other))

    return method


def test_package_lookup_does_not_compare_every_member_for_each_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for index in range(40):
        _write(tmp_path, f"packages/p{index:02}/src/m.py", "print(1)\n")
    original = Path.is_relative_to
    comparisons = Mock(side_effect=original)
    monkeypatch.setattr(Path, "is_relative_to", _as_method(comparisons))
    found = sources(tmp_path, ("{member}/src/**/*.py",))
    assert [(source.package, source.rel) for source in found] == [(f"p{index:02}", f"packages/p{index:02}/src/m.py") for index in range(40)]
    assert comparisons.call_count <= 2 * len(found)


@pytest.mark.parametrize("failing", [False, True])
def test_overlapping_members_keep_first_owner_findings_and_messages(tmp_path: Path, *, failing: bool) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\n")
    _write(tmp_path, "packages/a/nested/src/n.py", "print(2)\nprint(3)\n")
    _write(tmp_path, "outside.py", "print(4)\n")
    (tmp_path / "packages/a/nested/pyproject.toml").write_text('[project]\nname="nested"\n')
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*", "packages/a/nested"]\n')
    rule = Rule(
        "prints",
        "use the log",
        _prints,
        {"a": Row("outcome: allowed", 2 if failing else 3), "": Row("outcome: outside")},
        scope=("{member}/src/**/*.py", "outside.py"),
    )
    assert findings(rule, tmp_path) == {"": [1], "a": [1, 1, 2]}
    if failing:
        with pytest.raises(AssertionError) as error:
            check(rule, tmp_path)
        assert str(error.value) == "prints: use the log\nover: a has 3 hits, its row allows 2"
    else:
        check(rule, tmp_path)


def test_a_clean_repo_with_matching_rows_passes(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\nprint(2)\n")
    check(_rule({"a": Row("outcome: log it", 2)}), tmp_path)
    check(_rule({"a": Row("outcome: log it")}), tmp_path)


def test_a_new_hit_fails_with_the_fix_text_and_its_lines(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\n")
    with pytest.raises(AssertionError, match=r"prints: use the log\nnew: a at lines \[1\]"):
        check(_rule({}), tmp_path)


def test_a_hit_beyond_an_exact_count_fails(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\nprint(2)\n")
    with pytest.raises(AssertionError, match="over: a has 2 hits, its row allows 1"):
        check(_rule({"a": Row("debt: x", 1)}), tmp_path)


def test_a_row_without_a_hit_is_stale(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "x = 1\n")
    with pytest.raises(AssertionError, match="stale: gone has no hit"):
        check(_rule({"gone": Row("debt: x")}), tmp_path)


def test_a_row_counting_more_than_found_is_stale(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\n")
    with pytest.raises(AssertionError, match="stale: a has 1 hits, its row says 3"):
        check(_rule({"a": Row("debt: x", 3)}), tmp_path)


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param("   ", id="rest-290-1"),
        pytest.param("other: x", id="rest-290-3"),
    ],
)
def test_a_row_needs_a_reason_with_an_allowed_prefix(tmp_path: Path, reason: str) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\n")
    with pytest.raises(AssertionError, match="reason: a needs"):
        check(_rule({"a": Row(reason)}, kinds=("debt", "outcome")), tmp_path)


def test_without_kinds_any_non_blank_reason_passes(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\n")
    check(_rule({"a": Row("whatever")}), tmp_path)


def test_plant_returns_what_the_rule_finds_in_the_planted_source(tmp_path: Path) -> None:
    assert plant(_rule({}), tmp_path, "print(1)\n") == {"pkg": [1]}
    assert plant(_rule({}), tmp_path, "print(1)\n\nprint(2)\n", path="packages/q/src/q/n.py") == {"pkg": [1], "q": [1, 3]}


def test_rows_shares_one_reason_and_a_pair_sets_an_exact_count() -> None:
    assert rows("debt: r", "a", ("b", 2)) == {"a": Row("debt: r"), "b": Row("debt: r", 2)}


def test_debt_lists_only_debt_rows_grouped_by_rule() -> None:
    owed = Rule("one", "f", _prints, {**rows("debt: fix a", "a"), **rows("outcome: ok", "b")})
    clean = Rule("two", "f", _prints, rows("outcome: ok", "c"))
    other = Rule("three", "f", _prints, rows("debt: fix d", ("d", 2)))
    assert debt(owed, clean, other) == {"one": {"a": "debt: fix a"}, "three": {"d": "debt: fix d"}}
    assert debt_text(owed, clean, other) == "one (1)\n  a: fix a\nthree (1)\n  d: fix d"


def test_the_command_prints_the_debt_of_the_rules_a_module_defines(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    module = _write(
        tmp_path,
        "test_arch_x.py",
        "from any_arch import Rule, rows\nRULE = Rule('x', 'fix', lambda s: [], rows('debt: owed', 'k'))\n",
    )
    assert main([str(module)]) == 0
    assert capsys.readouterr().out == "x (1)\n  k: owed\n"


def test_the_command_refuses_a_path_it_cannot_load(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="cannot load"):
        main([str(tmp_path / "not_python.txt")])


_TODAY = date(2026, 12, 1)


def _debt_rule(row: Row, debt_until: date | None = None) -> Rule:
    return Rule("prints", "use the log", _prints, {"a": row}, debt_until=debt_until)


def _one_print(tmp_path: Path) -> None:
    _write(tmp_path, "packages/a/src/a/m.py", "print(1)\n")


def test_a_row_covers_its_key_through_its_last_day(tmp_path: Path) -> None:
    _one_print(tmp_path)
    check(_debt_rule(Row("outcome: kept", until=_TODAY)), tmp_path, today=_TODAY)


def test_a_row_past_its_until_fails_and_names_the_row(tmp_path: Path) -> None:
    _one_print(tmp_path)
    with pytest.raises(AssertionError, match=r"expired: a was covered until 2026-12-01"):
        check(_debt_rule(Row("outcome: kept", until=_TODAY)), tmp_path, today=date(2026, 12, 2))


def test_a_debt_row_with_no_date_fails(tmp_path: Path) -> None:
    _one_print(tmp_path)
    with pytest.raises(AssertionError, match=r"undated: a is debt"):
        check(_debt_rule(Row("debt: owed")), tmp_path, today=_TODAY)


def test_a_debt_row_takes_its_rules_deadline_and_it_expires_too(tmp_path: Path) -> None:
    _one_print(tmp_path)
    check(_debt_rule(Row("debt: owed"), debt_until=_TODAY), tmp_path, today=_TODAY)
    with pytest.raises(AssertionError, match=r"expired: a"):
        check(_debt_rule(Row("debt: owed"), debt_until=_TODAY), tmp_path, today=date(2026, 12, 2))


def test_a_row_of_its_own_date_wins_over_the_rules(tmp_path: Path) -> None:
    _one_print(tmp_path)
    check(_debt_rule(Row("debt: owed", until=date(2027, 1, 1)), debt_until=_TODAY), tmp_path, today=date(2026, 12, 2))


def test_rows_shares_one_until_across_its_keys() -> None:
    assert rows("debt: owed", "a", ("b", 2), until=_TODAY) == {"a": Row("debt: owed", None, _TODAY), "b": Row("debt: owed", 2, _TODAY)}
