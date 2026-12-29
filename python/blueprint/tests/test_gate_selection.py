from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from blueprint import gate_test, unit_runner

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def _planned(repo: Repo, args: str, *, whole: bool) -> tuple[int, list[tuple[list[str], str | None]]]:
    seen: list[tuple[list[str], str | None]] = []

    def fake(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        return 0, "packages/a/tests\tk1\npackages/b/tests\tk2\n" if stdin is None else ""

    code = gate_test.run(repo.root, whole=whole, receipts=None, lease_root=None, pytest_args=args, execute=fake, env=repo.env)
    return code, seen


@pytest.mark.parametrize(
    ("args", "paths", "options"),
    [
        ("./packages/a/tests/test_x.py::test_one -x", ["packages/a/tests/test_x.py::test_one"], "-x"),
        ("-k tests -m slow packages/a/tests/", ["packages/a/tests"], "-k tests -m slow"),
        ("tests/gone.py", ["tests/gone.py"], ""),
    ],
)
def test_a_named_path_is_all_that_is_planned(repo: Repo, args: str, paths: list[str], options: str) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    repo.write("packages/a/tests/test_x.py", "def test_one():\n    pass\n")
    repo.write("tests/test_root.py", "def test_root():\n    pass\n")
    code, seen = _planned(repo, args, whole=False)
    assert code == 0
    [(cmd, stdin)] = seen
    assert stdin == "".join(f"{path}\t\n" for path in paths)
    assert cmd[-1] == f"--pytest-args={options}"


def test_options_alone_keep_every_planned_suite(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
    repo.write("tests/test_root.py", "def test_root():\n    pass\n")
    _, seen = _planned(repo, "-k tests", whole=False)
    assert seen[-1][1] == "packages/a/tests\t\npackages/b/tests\t\n"


@pytest.mark.parametrize("declared", [False, True])
@pytest.mark.parametrize(
    "options", ["-k one_test", "-m slow", "--deselect=tests/test_x.py::test_one", "tests/test_x.py::test_one", "--unknown"]
)
def test_environment_selection_blanks_workspace_and_unit_keys(repo: Repo, options: str, *, declared: bool) -> None:
    if declared:
        _units(repo)
        with (repo.root / "pyproject.toml").open("a") as manifest:
            manifest.write(f'\n[tool.blueprint.test.env]\nPYTEST_ADDOPTS = "{options}"\n')
    else:
        repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\n')
        repo.env["PYTEST_ADDOPTS"] = options
    code, seen = _planned(repo, "", whole=False)
    assert code == 0
    assert seen[-1][1] == ("tests/a\t\ntests/b\t\n" if declared else "packages/a/tests\t\npackages/b/tests\t\n")


def _units(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "x"\n[tool.blueprint.test]\ncoverage = "coverage"\n'
        '[tool.blueprint.test.units.a]\npaths = ["tests/a"]\n[tool.blueprint.test.units.b]\npaths = ["tests/b"]\n',
    )
    for unit in ("a", "b"):
        repo.write(f"tests/{unit}/test_{unit}.py", f"def test_{unit}():\n    pass\n")


def test_a_named_file_of_a_unit_repo_runs_only_that_file_and_keeps_no_coverage(repo: Repo) -> None:
    _units(repo)
    code, seen = _planned(repo, "tests/a/test_a.py", whole=False)
    assert code == 0
    [(cmd, stdin)] = seen
    assert stdin == "tests/a/test_a.py\t\n"
    assert cmd[cmd.index("--") + 1 :][1:3] == ["-m", "blueprint.unit_runner"]


def test_a_named_path_no_unit_holds_is_refused(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _units(repo)
    repo.write("elsewhere/test_e.py", "def test_e():\n    pass\n")
    code, seen = _planned(repo, "elsewhere/test_e.py", whole=False)
    assert (code, seen) == (2, [])
    assert "elsewhere/test_e.py" in capsys.readouterr().err


@pytest.mark.long
def test_the_unit_runner_runs_a_named_file_and_stores_no_data_for_it(repo: Repo) -> None:
    _units(repo)
    repo.write("tests/a/test_other.py", "def test_other():\n    assert False\n")
    cache = repo.root / "cache"
    argv = ["--repo", str(repo.root), "--cache", str(cache), "--keys", '{"a": "k", "b": "k"}', "tests/a/test_a.py"]
    assert unit_runner.main(argv) == 0
    assert not list(cache.glob("*.cov"))
