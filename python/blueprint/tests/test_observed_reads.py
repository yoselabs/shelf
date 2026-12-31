from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import pytest
from gate_runner_python.stages import run_tests

from blueprint import gate_observed, gate_units, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_READS = (
    "from pathlib import Path\n\nROOT = Path(__file__).resolve().parents[1]\n\n\n"
    "def load(name):\n    return (ROOT / name).read_text()\n\n\n"
    "def test_reads_the_data():\n    assert load('data/value.txt').strip() == '1'\n"
)


_HEAD = (
    "import subprocess, sys, tempfile\nfrom pathlib import Path\n\nimport app\n\nROOT = Path(__file__).resolve().parents[1]\n\n\n"
    "def load(name):\n    return (ROOT / name).read_text()\n\n\n"
)


class _Cycle:
    def __init__(self, repo: Repo, tmp_path: Path, *, observe: bool = True) -> None:
        self.repo, self.cache, self.receipts = repo, tmp_path / "cache", tmp_path / "receipts.json"
        self.config = gate_units.Config((gate_units.Unit("app", ("tests",), observe=observe),), coverage="coverage", floor=0)

    def keys(self) -> tuple[dict[str, str], dict[str, str]]:
        return (
            gate_units.keys(self.repo.root, self.config, cache=self.cache),
            gate_units.static_keys(self.repo.root, self.config),
        )

    def run(self) -> str:
        keys, statics = self.keys()
        run = partial(run_tests, activity=lambda _cache: 0.0)
        code = unit_runner.run_units(
            self.repo.root,
            self.cache,
            self.config,
            ["tests"],
            [],
            whole=False,
            unit_keys=keys,
            execute=run,
            statics=statics,
            receipts=self.receipts,
        )
        assert code == 0
        return self.keys()[0]["app"]

    def key(self) -> str:
        return self.keys()[0]["app"]


@pytest.fixture
def cycle(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Cycle:
    monkeypatch.setenv("GATE_LEASE_ROOT", str(tmp_path / "leases"))
    monkeypatch.delenv("GATE_RUNNER_POOL_CLAIM", raising=False)
    repo.write("pyproject.toml", '[project]\nname="app"\nversion="0"\n[tool.coverage.run]\nsource=["app"]\n')
    repo.write("app/__init__.py", "")
    repo.write("data/value.txt", "1\n")
    repo.write("README.md", "docs\n")
    repo.write("tests/test_app.py", _READS)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    return _Cycle(repo, tmp_path)


def test_a_read_the_scan_cannot_name_makes_the_unit_run_until_it_has_a_record(cycle: _Cycle) -> None:
    assert cycle.key().startswith(gate_units.UNCACHED)


def test_a_passing_run_makes_the_unit_keyable_and_records_its_receipt(cycle: _Cycle) -> None:
    key = cycle.run()
    assert not key.startswith(gate_units.UNCACHED)
    assert unit_runner.data_file(cycle.cache, "app", key).is_file()
    assert key in cycle.receipts.read_text()
    assert cycle.key() == key


def test_changing_a_file_the_tests_read_changes_the_key(cycle: _Cycle) -> None:
    key = cycle.run()
    cycle.repo.write("data/value.txt", "2\n")
    assert cycle.key() != key


def test_changing_a_file_nothing_read_keeps_the_key(cycle: _Cycle) -> None:
    key = cycle.run()
    cycle.repo.write("README.md", "other docs\n")
    cycle.repo.write("notes/new.md", "new\n")
    assert cycle.key() == key


def test_changing_the_tests_or_the_code_they_reach_runs_the_unit_again(cycle: _Cycle) -> None:
    cycle.repo.write("tests/test_app.py", _HEAD + "def test_reads():\n    assert load('data/value.txt') and app\n")
    cycle.run()
    cycle.repo.write("app/__init__.py", "CHANGED = 1\n")
    assert cycle.key().startswith(gate_units.UNCACHED)


def test_a_file_added_to_a_folder_the_tests_listed_changes_the_key(cycle: _Cycle) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        _HEAD + "def test_lists():\n    assert load('data/value.txt')\n    assert sorted(p.name for p in (ROOT / 'data').iterdir())\n",
    )
    key = cycle.run()
    cycle.repo.write("data/more.txt", "x\n")
    assert cycle.key() != key


def test_a_file_a_started_program_is_told_about_is_an_input(cycle: _Cycle) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        _HEAD + "def test_cat():\n    assert load('data/other.txt')\n"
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
        ("subprocess.run(['true'], cwd=ROOT, check=True)\n", "cannot follow"),
        ("subprocess.run([sys.executable, '-c', '1'], env={}, check=True)\n", "cannot follow"),
    ],
)
def test_a_run_that_leaves_the_tree_changed_or_works_inside_it_is_not_keyed(
    cycle: _Cycle, capfd: pytest.CaptureFixture[str], body: str, why: str
) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        _HEAD + f"def test_it():\n    load('data/value.txt')\n    {body}",
    )
    cycle.repo.git("add", "-A")
    cycle.repo.git("commit", "-qm", "test")
    assert cycle.run().startswith(gate_units.UNCACHED)
    assert why in capfd.readouterr().err
    assert gate_observed.load(cycle.cache, "app", cycle.keys()[1]["app"]) is None


def test_a_unit_that_did_not_ask_for_observed_reads_keeps_running(repo: Repo, tmp_path: Path, cycle: _Cycle) -> None:
    plain = _Cycle(repo, tmp_path, observe=False)
    assert plain.run().startswith(gate_units.UNCACHED)


def test_changing_the_project_settings_runs_the_unit_again(cycle: _Cycle) -> None:
    cycle.run()
    cycle.repo.write("pyproject.toml", '[project]\nname="app"\nversion="1"\n[tool.coverage.run]\nsource=["app"]\n')
    assert cycle.key().startswith(gate_units.UNCACHED)


def test_git_that_works_outside_the_repository_does_not_stop_the_unit_being_keyed(cycle: _Cycle) -> None:
    cycle.repo.write(
        "tests/test_app.py",
        _HEAD + "def test_git(tmp_path):\n    assert load('data/value.txt')\n"
        "    subprocess.run(['git', 'rev-parse', '--local-env-vars'], check=True, capture_output=True)\n"
        "    subprocess.run(['git', '-C', str(tmp_path), 'init', '-q'], check=True)\n",
    )
    assert not cycle.run().startswith(gate_units.UNCACHED)
