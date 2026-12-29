from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from blueprint import gate_units, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.mark.parametrize("mode", ["coverage", "pytest-cov"])
def test_unreadable_subprocess_data_is_named_and_cannot_increase_coverage(
    repo: Repo, tmp_path: Path, capfd: pytest.CaptureFixture[str], mode: str
) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "app"\nversion = "0"\n[tool.coverage.run]\nsource = ["app"]\nparallel = true\n',
    )
    repo.write("app/__init__.py", "")
    repo.write("app/code.py", "def used():\n    return 1\n\ndef missed():\n    return 2\n")
    repo.write(
        "tests/test_app.py",
        "import os\nimport subprocess\nimport sys\nfrom app.code import used\n\n"
        "def test_used():\n"
        "    assert used() == 1\n"
        "    subprocess.run([sys.executable, '-c', "
        "\"import os; from pathlib import Path; Path(os.environ['COVERAGE_FILE'] + '.broken-child').write_bytes(b'broken')\"], "
        "check=True)\n",
    )
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage=mode, floor=50)
    cache = tmp_path / "cache"
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], marks=False, unit_keys=keys) == 0
    captured = capfd.readouterr()
    assert "broken-child" in captured.out + captured.err
    assert unit_runner.combine(repo.root, cache, config, keys) == 0
    strict = gate_units.Config(config.units, coverage=mode, floor=100)
    assert unit_runner.combine(repo.root, cache, strict, keys) == 1


def test_a_unit_with_only_unreadable_data_fails(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage="coverage", floor=0)
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    broken = unit_runner.data_file(tmp_path, "app", keys["app"])
    broken.write_bytes(b"broken")
    assert unit_runner.combine(tmp_path, tmp_path, config, keys) == 1
    captured = capfd.readouterr()
    assert str(broken) in captured.out + captured.err


def test_an_unreadable_cached_unit_cannot_be_omitted(repo: Repo, tmp_path: Path) -> None:
    repo.write("tests/test_app.py", "def test_app():\n    assert 1 + 1 == 2\n")
    cache = tmp_path / "cache"
    config = gate_units.Config((gate_units.Unit("app", ("tests",)),), coverage="coverage", floor=0)
    keys: dict[str, str] = {"app": "a" * unit_runner.KEY_LENGTH}
    assert unit_runner.run_units(repo.root, cache, config, ["tests"], [], marks=False, unit_keys=keys) == 0
    config = gate_units.Config((*config.units, gate_units.Unit("other", ("other",))), coverage="coverage", floor=0)
    keys["other"] = "b" * unit_runner.KEY_LENGTH
    unit_runner.data_file(cache, "other", keys["other"]).write_bytes(b"broken")
    assert unit_runner.combine(repo.root, cache, config, keys) == 1
