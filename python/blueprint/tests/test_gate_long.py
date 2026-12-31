from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from python.blueprint.tests.runtime_support import gate_execute

from blueprint import gate_test

if TYPE_CHECKING:
    from blueprint.testing import Repo


_WORKSPACE = '[project]\nname = "x"\n'


def _long_unit(repo: Repo, coverage: str) -> None:
    repo.write(
        "pyproject.toml",
        _WORKSPACE
        + "[tool.blueprint.test]\n"
        + f'coverage = "{coverage}"\n'
        + ('pytest-args = ["-p", "pytest_cov"]\n' if coverage == "pytest-cov" else "")
        + '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n'
        + '[tool.pytest.ini_options]\naddopts = "--strict-markers"\n',
    )
    repo.write("src/app/__init__.py", "")
    repo.write("src/app/value.py", "VALUE = 1\n")
    repo.write("conftest.py", "import sys\nsys.path.insert(0, 'src')\n")
    body = (
        "from pathlib import Path\nimport pytest\nfrom app.value import VALUE\n"
        "def test_regular():\n    assert VALUE == 1\n    with Path('runs').open('a') as log:\n        log.write('n')\n"
        "@pytest.mark.slow\ndef test_slow():\n    with Path('runs').open('a') as log:\n        log.write('s')\n"
        "@pytest.mark.long\ndef test_long():\n    with Path('runs').open('a') as log:\n        log.write('l')\n"
        "@pytest.mark.long\n@pytest.mark.slow\ndef test_both():\n"
        "    with Path('runs').open('a') as log:\n        log.write('b')\n"
    )
    repo.write("tests/a/test_a.py", body)


def _run_long_unit(repo: Repo, args: str | None = None, *, whole: bool) -> int:
    return gate_test.run(
        repo.root,
        whole=whole,
        receipts=repo.root / "r.json",
        lease_root=repo.root / "leases",
        cache=repo.root / "cache",
        env={
            **{name: value for name, value in repo.env.items() if name != "PYTEST_DEBUG_TEMPROOT"},
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        },
        pytest_args=args,
        execute=gate_execute,
    )


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
def test_every_gate_coverage_mode_removes_passed_test_temp_paths(repo: Repo, coverage: str) -> None:
    _long_unit(repo, coverage)
    repo.write(
        "tests/a/test_a.py",
        "from pathlib import Path\nfrom app.value import VALUE\n"
        "def test_first(tmp_path):\n    assert VALUE == 1\n    Path('previous').write_text(str(tmp_path))\n"
        "def test_next():\n    assert not Path(Path('previous').read_text()).exists()\n",
    )
    assert _run_long_unit(repo, whole=False) == 0


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
def test_legacy_markers_run_by_default_and_explicit_runs_ignore_receipts(repo: Repo, coverage: str) -> None:
    _long_unit(repo, coverage)

    def runs() -> str:
        return "".join(sorted((repo.root / "runs").read_text()))

    assert _run_long_unit(repo, whole=False) == 0
    assert runs() == "blns"
    assert _run_long_unit(repo, whole=False) == 0
    assert runs() == "blns"
    assert _run_long_unit(repo, "-m long", whole=False) == 0
    assert runs() == "bbllns"
    assert _run_long_unit(repo, whole=True) == 0
    assert runs() == "bbblllnnss"


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
@pytest.mark.parametrize("file", ["tests/a/test_a.py", "src/app/value.py"])
def test_source_and_test_edits_rerun_every_duration_marker(repo: Repo, coverage: str, file: str) -> None:
    _long_unit(repo, coverage)
    assert _run_long_unit(repo, whole=False) == 0
    assert "".join(sorted((repo.root / "runs").read_text())) == "blns"
    repo.write(file, (repo.root / file).read_text() + "\n")
    assert _run_long_unit(repo, whole=False) == 0
    assert "".join(sorted((repo.root / "runs").read_text())) == "bbllnnss"


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
def test_legacy_marks_setting_no_longer_filters_tests(repo: Repo, coverage: str) -> None:
    _long_unit(repo, coverage)
    manifest = (repo.root / "pyproject.toml").read_text()
    repo.write("pyproject.toml", manifest.replace("[tool.blueprint.test]\n", '[tool.blueprint.test]\nmarks = "not slow"\n'))
    assert _run_long_unit(repo, whole=False) == 0
    assert "".join(sorted((repo.root / "runs").read_text())) == "blns"


@pytest.mark.parametrize("coverage", ["", "coverage", "pytest-cov"])
def test_a_failure_with_a_legacy_marker_cannot_receive_a_pass_receipt(repo: Repo, coverage: str) -> None:
    repo.write(
        "pyproject.toml",
        _WORKSPACE
        + f'[tool.blueprint.test]\ncoverage = "{coverage}"\n'
        + ('pytest-args = ["-p", "pytest_cov"]\n' if coverage == "pytest-cov" else "")
        + '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n'
        + '[tool.pytest.ini_options]\naddopts = "--strict-markers"\nmarkers = ["long: opt in"]\n',
    )
    repo.write("tests/a/test_a.py", "import pytest\n@pytest.mark.long\ndef test_long():\n    assert False\n")

    assert _run_long_unit(repo, whole=False) != 0
    assert _run_long_unit(repo, whole=False) != 0
    assert _run_long_unit(repo, "-m long", whole=False) != 0
