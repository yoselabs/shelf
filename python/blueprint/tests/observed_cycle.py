from __future__ import annotations

import os
from functools import partial
from typing import TYPE_CHECKING

import pytest
from gate_runner_python.stages import run_tests

from blueprint import gate_units, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_READS = (
    "from pathlib import Path\n\nROOT = Path(__file__).resolve().parents[1]\n\n\n"
    "def load(name):\n    return (ROOT / name).read_text()\n\n\n"
    "def test_reads_the_data():\n    assert load('data/value.txt').strip() == '1'\n"
)


HEAD = (
    "import subprocess, sys, tempfile\nfrom pathlib import Path\n\nimport app\n\nROOT = Path(__file__).resolve().parents[1]\n\n\n"
    "def load(name):\n    return (ROOT / name).read_text()\n\n\n"
)


class Cycle:
    def __init__(self, repo: Repo, tmp_path: Path, *, observe: bool = True) -> None:
        self.repo, self.cache, self.receipts = repo, tmp_path / "cache", tmp_path / "receipts.json"
        self.config = gate_units.Config((gate_units.Unit("app", ("tests",), observe=observe),), coverage="coverage", floor=0)

    def keys(self) -> tuple[dict[str, str], dict[str, str]]:
        return (
            gate_units.keys(self.repo.root, self.config, env=dict(os.environ), cache=self.cache),
            gate_units.static_keys(self.repo.root, self.config, env=dict(os.environ)),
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
def cycle(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Cycle:
    monkeypatch.setenv("GATE_LEASE_ROOT", str(tmp_path / "leases"))
    monkeypatch.delenv("GATE_RUNNER_POOL_CLAIM", raising=False)
    repo.write("pyproject.toml", '[project]\nname="app"\nversion="0"\n[tool.coverage.run]\nsource=["app"]\n')
    repo.write("app/__init__.py", "")
    repo.write("data/value.txt", "1\n")
    repo.write("README.md", "docs\n")
    repo.write("tests/test_app.py", _READS)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    return Cycle(repo, tmp_path)
