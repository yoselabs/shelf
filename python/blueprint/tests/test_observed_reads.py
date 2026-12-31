from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from python.blueprint.tests.observed_cycle import HEAD, Cycle

from blueprint import gate_observed, gate_units, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def test_a_read_the_scan_cannot_name_makes_the_unit_run_until_it_has_a_record(cycle: Cycle) -> None:
    assert cycle.key().startswith(gate_units.UNCACHED)


def test_a_passing_run_makes_the_unit_keyable_and_records_its_receipt(cycle: Cycle) -> None:
    key = cycle.run()
    assert not key.startswith(gate_units.UNCACHED)
    assert unit_runner.data_file(cycle.cache, "app", key).is_file()
    assert key in cycle.receipts.read_text()
    assert cycle.key() == key


def test_changing_a_file_the_tests_read_changes_the_key(cycle: Cycle) -> None:
    key = cycle.run()
    cycle.repo.write("data/value.txt", "2\n")
    assert cycle.key() != key


def test_changing_a_file_nothing_read_keeps_the_key(cycle: Cycle) -> None:
    key = cycle.run()
    cycle.repo.write("README.md", "other docs\n")
    cycle.repo.write("NOTES.md", "new\n")
    assert cycle.key() == key


def test_changing_the_tests_or_the_code_they_reach_runs_the_unit_again(cycle: Cycle) -> None:
    cycle.repo.write("tests/test_app.py", HEAD + "def test_reads():\n    assert load('data/value.txt') and app\n")
    cycle.run()
    cycle.repo.write("app/__init__.py", "CHANGED = 1\n")
    assert cycle.key().startswith(gate_units.UNCACHED)


def test_a_file_added_to_a_folder_the_tests_listed_changes_the_key(cycle: Cycle) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        HEAD + "def test_lists():\n    assert load('data/value.txt')\n    assert sorted(p.name for p in (ROOT / 'data').iterdir())\n",
    )
    key = cycle.run()
    cycle.repo.write("data/more.txt", "x\n")
    assert cycle.key() != key


def test_a_file_a_started_program_is_told_about_is_an_input(cycle: Cycle) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        HEAD + "def test_cat():\n    assert load('data/other.txt')\n"
        "    shown = str(ROOT / 'data/value.txt')\n"
        "    assert subprocess.run(['cat', shown], cwd=tempfile.gettempdir(), check=True, capture_output=True).stdout\n",
    )
    cycle.repo.write("data/other.txt", "o\n")
    key = cycle.run()
    cycle.repo.write("data/value.txt", "2\n")
    assert cycle.key() != key


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("(ROOT / 'made.txt').write_text('x')\n", "changed files in the repository"),
        ("subprocess.run(['ls'], cwd=ROOT, check=True)\n", "cannot follow"),
        ("subprocess.run([sys.executable, '-c', '1'], env={}, check=True)\n", "without the recorder"),
    ],
)
def test_a_run_that_leaves_the_tree_changed_or_works_inside_it_is_not_keyed(
    cycle: Cycle, capfd: pytest.CaptureFixture[str], body: str, why: str
) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        HEAD + f"def test_it():\n    load('data/value.txt')\n    {body}",
    )
    cycle.repo.git("add", "-A")
    cycle.repo.git("commit", "-qm", "test")
    assert cycle.run().startswith(gate_units.UNCACHED)
    assert why in capfd.readouterr().err
    assert gate_observed.load(cycle.cache, "app", cycle.keys()[1]["app"]) is None


def test_a_unit_that_did_not_ask_for_observed_reads_keeps_running(repo: Repo, tmp_path: Path, cycle: Cycle) -> None:
    plain = Cycle(repo, tmp_path, observe=False)
    assert plain.run().startswith(gate_units.UNCACHED)


def test_changing_the_project_settings_runs_the_unit_again(cycle: Cycle) -> None:
    cycle.run()
    cycle.repo.write("pyproject.toml", '[project]\nname="app"\nversion="1"\n[tool.coverage.run]\nsource=["app"]\n')
    assert cycle.key().startswith(gate_units.UNCACHED)


def test_git_that_works_outside_the_repository_does_not_stop_the_unit_being_keyed(cycle: Cycle) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        HEAD + "def test_git():\n    assert load('data/value.txt')\n"
        "    subprocess.run(['git', 'rev-parse', '--local-env-vars'], check=True, capture_output=True)\n"
        "    subprocess.run(['git', '-C', tempfile.mkdtemp(), 'init', '-q'], check=True)\n",
    )
    assert not cycle.run().startswith(gate_units.UNCACHED)
