from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner_python import Rules, affected, affected_packages, workspace
from gate_runner_python.suite_reads import with_test_readers


@pytest.fixture(scope="module")
def selection_rules() -> Rules:
    repo = Path(__file__).resolve().parents[1]
    graph, plugins = workspace(repo)
    return with_test_readers(repo, Rules.load(repo), set(graph), plugins)


@pytest.mark.parametrize(
    ("path", "owner"),
    [
        ("packages/blueprint/tests/test_project_cwd.py", "blueprint"),
        ("packages/any-printable/tests/test_printable.py", "any-printable"),
    ],
)
def test_a_private_package_test_edit_selects_only_its_own_suite(path: str, owner: str, selection_rules: Rules) -> None:
    repo = Path(__file__).resolve().parents[1]
    assert (repo / path).is_file()
    assert affected_packages(repo, [path], rules=selection_rules) == {owner}


@pytest.mark.slow(budget=45, reason="plans test selection over the whole workspace; a release run with coverage took 28 s on the clock")
@pytest.mark.parametrize("name", ["rule-floor", "escapes", "setting-ignores", "constructs"])
def test_rule_records_select_their_reader_instead_of_every_package(name: str, selection_rules: Rules) -> None:
    repo = Path(__file__).resolve().parents[1]
    assert affected_packages(repo, [f".config/{name}.json"], rules=selection_rules) == {"blueprint", "blueprint-engine"}


@pytest.mark.parametrize(
    ("path", "selected"),
    [("docs/doctrine.md", False), ("packages/any-sandbox/src/any_sandbox/__init__.py", True)],
)
def test_sandbox_tests_follow_the_package_they_exercise(path: str, selection_rules: Rules, *, selected: bool) -> None:
    repo = Path(__file__).resolve().parents[1]
    assert ("tests/test_any_sandbox.py" in affected(repo, [path], rules=selection_rules)) is selected


@pytest.mark.slow(budget=65, reason="a release run on a busy box measured 36 s on the clock")
@pytest.mark.parametrize("test", ["test_one_gate_per_tree.py", "test_preset_refresh_script.py", "test_preset_snapshot_is_fresh.py"])
def test_blueprint_wiring_tests_skip_other_packages(test: str, selection_rules: Rules) -> None:
    repo = Path(__file__).resolve().parents[1]
    assert f"tests/{test}" not in affected(repo, ["packages/any-printable/src/any_printable/__init__.py"], rules=selection_rules)
