from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint import floor, grants, toolchain
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from blueprint.testing import Repo

_TODAY = date(2026, 12, 25)
_RUFF = '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
_PYREFLY = '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'
_PROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n\n'


def _consumer(repo: Repo, extra: str = "", *, ruff: str = _RUFF, pyrefly: str = _PYREFLY) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("pyproject.toml", _PROJECT + ruff + pyrefly + extra)
    repo.write("src/c/__init__.py", "")


def _problems(repo: Repo) -> str:
    return "\n".join(floor.problems(repo.root, _TODAY))


def _approve(repo: Repo, rule: str, file: str) -> None:
    repo.write(
        ".config/blueprint.toml",
        f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\nreason = "why"\ndecided_by = "owner"\nconfirmed_on = 2026-12-25\n',
    )


def test_a_repo_that_extends_the_floor_and_adds_rules_passes(repo: Repo) -> None:
    added = (
        '[tool.ruff.lint]\nextend-select = ["E501"]\n'
        '[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"os.system".msg = "use subprocess.run"\n'
    )
    raised = '[tool.pyrefly.errors]\nexplicit-any = "error"\n'
    _consumer(repo, added + raised)
    assert _problems(repo) == ""
    assert grants.unsigned(repo.root, _TODAY) == [], "adding a rule needs nobody's yes"


@pytest.mark.parametrize(
    ("table", "said"),
    [
        ('[tool.ruff.lint]\nselect = ["E"]\n', "ruff.lint.select"),
        ('[tool.ruff.lint]\nignore = ["E501"]\n', "ruff.lint.ignore"),
        ('[tool.ruff.lint]\nextend-ignore = ["E501"]\n', "ruff.lint.extend-ignore"),
        ('[tool.ruff]\nignore = ["E501"]\n', "ruff.ignore"),
        ('[tool.ruff.lint.per-file-ignores]\n"src/**" = ["ANN"]\n', "per-file-ignores"),
        ('[tool.ruff.lint.extend-per-file-ignores]\n"src/c/__init__.py" = ["ANN"]\n', "ANN"),
        ('[tool.ruff]\nexclude = ["src"]\n', "ruff.exclude"),
        ('[tool.ruff]\nextend-exclude = ["src"]\n', "ruff.extend-exclude"),
        ('[tool.ruff.lint]\nexclude = ["src"]\n', "ruff.lint.exclude"),
        ('[tool.ruff.format]\nexclude = ["src"]\n', "ruff.format.exclude"),
        ("[tool.ruff.lint]\npreview = false\n", "ruff.lint.preview"),
        ("[tool.ruff.lint.mccabe]\nmax-complexity = 12\n", "max-complexity"),
        ("[tool.ruff.lint.pylint]\nmax-args = 9\n", "max-args"),
        ("[tool.ruff.lint.pylint]\nmax-branches = 99\n", "max-branches"),
        ('[tool.ruff.lint.flake8-builtins]\nallowed-modules = ["types"]\n', "flake8-builtins"),
        ('[tool.ruff.lint]\ndummy-variable-rgx = ".*"\n', "dummy-variable-rgx"),
        ('[tool.ruff.lint.pydocstyle]\nconvention = "google"\n', "pydocstyle"),
        ('[tool.ruff]\nbuiltins = ["x"]\n', "ruff.builtins"),
        ('[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"os.system" = {}\n', "msg"),
        ('[tool.shelf-preset]\nruff-select-extra = ["D"]\n', "shelf-preset"),
        ("[tool.ruff]\nline-length = 200\n", "line-length"),
        ("[tool.pyrefly.errors]\nexplicit-any = false\n", "explicit-any"),
        ('[tool.pyrefly.errors]\nexplicit-any = "warn"\n', "explicit-any"),
        ('[tool.pyrefly.errors]\nexplicit-any = "ignore"\n', "explicit-any"),
        ('[tool.pyrefly.errors]\nexplicit-any = "info"\n', "explicit-any"),
        ('[[tool.pyrefly.sub-config]]\nmatches = "src/**"\n', "sub-config"),
        ('[tool.pyrefly]\npreset = "off"\n', "pyrefly.preset"),
        ('[tool.pyrefly]\nproject-excludes = ["src"]\n', "project-excludes"),
        ("[tool.pyrefly]\nuse-ignore-files = true\n", "use-ignore-files"),
        ('[tool.pyrefly]\nignore-missing-imports = ["x"]\n', "ignore-missing-imports"),
        ('[tool.pyrefly]\nreplace-imports-with-any = ["x"]\n', "replace-imports-with-any"),
        ('[tool.pyrefly]\nbaseline = "b.json"\n', "pyrefly.baseline"),
    ],
)
def test_every_way_to_weaken_is_refused(repo: Repo, table: str, said: str) -> None:
    ruff, pyrefly, extra = _RUFF, _PYREFLY, table
    for head, is_ruff in (("[tool.ruff]\n", True), ("[tool.pyrefly]\n", False)):
        if table.startswith(head):
            extra = ""
            ruff, pyrefly = (_RUFF + table[len(head) :], _PYREFLY) if is_ruff else (_RUFF, _PYREFLY + table[len(head) :])
    _consumer(repo, extra, ruff=ruff, pyrefly=pyrefly)
    assert said in _problems(repo)


@pytest.mark.parametrize(("ruff", "pyrefly"), [("", _PYREFLY), ('[tool.ruff.lint]\nextend-select = ["E501"]\n', _PYREFLY), (_RUFF, "")])
def test_a_config_that_does_not_extend_the_floor_is_refused(repo: Repo, ruff: str, pyrefly: str) -> None:
    _consumer(repo, ruff=ruff, pyrefly=pyrefly)
    assert "extend" in _problems(repo)


def test_a_nested_config_must_chain_to_the_floor(repo: Repo) -> None:
    _consumer(repo)
    repo.write("packages/p/pyproject.toml", '[tool.ruff]\nextend = "../../pyproject.toml"\n')
    assert _problems(repo) == ""
    repo.write("packages/q/ruff.toml", '[lint]\nextend-select = ["E501"]\n')
    assert "packages/q/ruff.toml" in _problems(repo)


def test_a_nested_config_cannot_weaken_either(repo: Repo) -> None:
    _consumer(repo)
    repo.write("packages/p/pyproject.toml", '[tool.ruff]\nextend = "../../pyproject.toml"\n[tool.ruff.lint]\nignore = ["E501"]\n')
    assert "packages/p/pyproject.toml" in _problems(repo)


def test_a_python_file_under_no_config_is_refused(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("backend/pyproject.toml", _PROJECT + _RUFF.replace('".', '"../.') + _PYREFLY.replace('".', '"../.'))
    repo.write("backend/a.py", "")
    repo.write("tools/b.py", "")
    assert "tools/b.py" in _problems(repo)


def test_a_line_length_at_or_below_the_floors_is_free(repo: Repo) -> None:
    _consumer(repo, ruff=_RUFF + "line-length = 100\n")
    assert _problems(repo) == ""


def test_one_approved_rule_in_one_file_is_the_exit(repo: Repo) -> None:
    _consumer(repo, '[tool.ruff.lint.extend-per-file-ignores]\n"src/c/__init__.py" = ["ANN"]\n')
    _approve(repo, "ignore:ANN", "src/c/__init__.py")
    assert _problems(repo) == ""


def test_an_approved_setting_is_the_exit(repo: Repo) -> None:
    _consumer(repo, "[tool.ruff.lint.mccabe]\nmax-complexity = 12\n")
    _approve(repo, "floor:ruff.lint.mccabe.max-complexity", "pyproject.toml")
    assert _problems(repo) == ""


def test_the_gate_step_fails_on_a_weakened_config(repo: Repo) -> None:
    _consumer(repo, '[tool.ruff.lint]\nignore = ["E501"]\n')
    result = run_cli(["gate", "preset", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "ruff.lint.ignore" in result.stderr


def _ruff(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    argv = [*toolchain.for_stack("python").argv("ruff", repo.root), "check", "--no-cache", *args]
    return subprocess.run(argv, cwd=repo.root, capture_output=True, text=True, check=False)


def test_the_base_parses_with_the_installed_ruff_without_a_warning_and_relaxes_only_tests(repo: Repo) -> None:
    _consumer(repo)
    repo.write("tests/test_a.py", "assert 1\n")
    repo.write("src/c/a.py", "assert 1\n")
    result = _ruff(repo, "--output-format", "json", "tests/test_a.py", "src/c/a.py")
    assert result.stderr == ""
    found = {(Path(d["filename"]).name, d["code"]) for d in json.loads(result.stdout)}
    assert ("a.py", "S101") in found
    assert ("test_a.py", "S101") not in found


def test_the_base_pyrefly_config_parses_and_a_repo_adds_to_it(repo: Repo) -> None:
    _consumer(repo)
    repo.write("src/c/a.py", "def f(a):\n    return a\n")
    argv = [*toolchain.for_stack("python").argv("pyrefly", repo.root), "check", "--config", "pyproject.toml", "src/c/a.py"]
    result = subprocess.run(argv, cwd=repo.root, capture_output=True, text=True, check=False)
    assert "implicit-any-parameter" in result.stdout + result.stderr


def test_the_render_writes_the_base_files(repo: Repo, tmp_path: Path) -> None:
    repo.write("pyproject.toml", _PROJECT)
    repo.write("src/c/__init__.py", "")
    assert run_cli(["gate", "render", "--repo", str(repo.root)]).returncode == 0
    base = repo.root / ".config/blueprint/ruff.base.toml"
    assert "never edit" in base.read_text().splitlines()[0]
    base.write_text(base.read_text().replace('"CPY001"', '"CPY001", "E501"'))
    assert run_cli(["gate", "render", "--check", "--repo", str(repo.root)]).returncode != 0


@pytest.mark.parametrize(("decided_by", "judged"), [("owner", False), ("agent", True)])
def test_a_fixture_folder_the_owner_excepted_from_detection_is_not_judged(repo: Repo, decided_by: str, judged: bool) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write(
        "pyproject.toml",
        '[project]\nname = "c"\n[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
        '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n',
    )
    repo.write("fixtures/a/pyproject.toml", '[project]\nname = "f"\n[tool.ruff]\nline-length = 80\n')
    repo.write("fixtures/a/x.py", "")
    repo.write("x.py", "")
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "detection"\nscope = "fixtures"\nreason = "planted defects"\n'
        f'expires = 2999-01-01\ndecided_by = "{decided_by}"\nconfirmed_on = 2026-01-01\n',
    )
    assert bool(floor.problems(repo.root, date(2026, 12, 26))) is judged
