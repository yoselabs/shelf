from __future__ import annotations

import subprocess
import tomllib
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_fix, gate_hook, gate_py, render
from blueprint.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_PYPROJECT = """\
[project]
name = "x"

[tool.blueprint.gate]
release-gate = true
spell-paths = ["src", "README.md"]
steps = ["arch", "tag-check"]

[tool.blueprint.test]
floor = 80

[tool.ruff]
line-length = 100
"""


def _repo(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")
    repo.write("src/a.py", "x = 1\n")
    repo.write("README.md", "hello\n")
    repo.write("tests/test_a.py", "def test_a():\n    assert True\n")


def test_the_repos_extra_steps_join_check_and_their_whole_form_joins_check_all(repo: Repo) -> None:
    _repo(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert '"test" "stdlib-shadow" "dep-audit" "scripts" "arch" "tag-check")' in base
    assert '"test-all" "stdlib-shadow" "dep-audit" "scripts-all" "arch" "tag-check")' in base
    assert '"lint-changed"' in base
    assert '"lint" "typecheck-all" "deps-all"' in base


def test_deps_checks_the_packages_the_change_reaches_and_deps_all_every_package(repo: Repo) -> None:
    _repo(repo)
    python = render.parts(repo.root)[".config/blueprint/python.just"]
    assert "deps scope=" in python
    assert "gate_runner_python packages" in python
    assert "pkgs=$every" in python
    assert 'deps-all: (deps "all")' in python


def test_typecheck_is_the_engine_command_and_typecheck_all_the_whole_project(repo: Repo) -> None:
    _repo(repo)
    python = render.parts(repo.root)[".config/blueprint/python.just"]
    assert "uv run blueprint gate typecheck --scope '{{ scope }}'" in python
    assert 'typecheck-all: (typecheck "all")' in python


def test_check_all_runs_the_extension_point_too(repo: Repo) -> None:
    _repo(repo)
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    assert "check-all: beads-lint" in base
    assert base.split("check-all:")[1].splitlines()[0].endswith("check-extra")


@pytest.mark.parametrize("setting", ["", "release-gate = false", 'release-gate = "true"', "release-gate = 1", "release-gate = true"])
def test_only_an_explicit_boolean_enables_the_release_gate(repo: Repo, setting: str) -> None:
    repo.write("pyproject.toml", f"[tool.blueprint.gate]\n{setting}\n")
    assert gate_py.release_gate(repo.root) is (setting == "release-gate = true")


def test_the_python_fenced_in_a_document_is_neither_checked_nor_formatted(repo: Repo) -> None:
    _repo(repo)
    snippet = "# t\n\n```python\nx=  1\n```\n"
    repo.write("src/README.md", snippet)
    assert gate_py.lint(repo.root) == 0
    assert gate_py.format_(repo.root) == 0
    assert (repo.root / "src" / "README.md").read_text(encoding="utf-8") == snippet


@pytest.mark.parametrize(("codes", "expected"), [((-15, 0), -15), ((0, -9), -9), ((2, 1), 2), ((0, 3), 3)])
def test_lint_runs_all_tools_and_preserves_first_failure(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, codes: tuple[int, int], expected: int
) -> None:
    _repo(repo)
    calls: list[list[str]] = []

    def lint_process(command: list[str], _repo: Path) -> int:
        calls.append(command)
        return codes[len(calls) - 1]

    monkeypatch.setattr(gate_py, "_call", lint_process)
    assert gate_py.lint(repo.root) == expected
    assert len(calls) == 2


def test_the_changed_form_skips_when_nothing_changed(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo(repo)
    monkeypatch.setattr(gate_py, "changed", lambda *_a, **_k: [])
    assert gate_py.lint_changed(repo.root) == 0
    assert "skipped lint" in capsys.readouterr().out


def test_the_changed_form_checks_everything_when_no_base_can_be_told(repo: Repo) -> None:
    _repo(repo)
    repo.write("src/bad.py", "import os\n")
    assert gate_py.lint_changed(repo.root) == 1


_OUT = """\
[project]
name = "x"

[tool.blueprint.gate]
spell-paths = [".."]
"""


def _based_backend(repo: Repo, tmp_path: Path) -> Path:
    repo.write("backend/pyproject.toml", _OUT)
    repo.write("backend/uv.lock", "")
    repo.write("backend/src/a.py", "x = 1\n")
    repo.write("tools/t.py", "x = 1\n")
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, timeout=60)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    repo.git("remote", "add", "origin", str(remote))
    repo.git("push", "-q", "-u", "origin", "main")
    return repo.root / "backend"


def test_a_path_that_leaves_the_stack_folder_selects_tracked_and_untracked_changes(repo: Repo, tmp_path: Path) -> None:
    pytest.importorskip("gate_runner")
    backend = _based_backend(repo, tmp_path)
    repo.write("tools/t.py", "x = 2\n")
    repo.write("tools/new.py", "y = 1\n")
    repo.write("elsewhere/e.py", "z = 1\n")
    found = gate_py.changed(backend, [gate_py.everywhere(backend)], gate_py.LINT_CONFIGS, scope="changed")
    assert sorted(found or []) == ["../elsewhere/e.py", "../tools/new.py", "../tools/t.py"]


@pytest.mark.parametrize("form", ["lint_changed", "spell_changed"])
def test_the_changed_form_fails_on_a_violation_above_the_stack_folder(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], form: str
) -> None:
    pytest.importorskip("gate_runner")
    backend = _based_backend(repo, tmp_path)
    repo.write("tools/t.py", "import os\n# a " + "re" + "cie" + "ve typo\n")
    assert getattr(gate_py, form)(backend) != 0
    assert "skipped" not in capsys.readouterr().out


def test_the_commit_hook_lints_a_staged_file_above_the_stack_folder(repo: Repo, tmp_path: Path) -> None:
    backend = _based_backend(repo, tmp_path)
    repo.write("tools/t.py", "import os\n")
    repo.git("add", "-A")
    assert gate_hook.run(backend.parent, repo.env) != 0


def test_the_lint_step_starts_on_a_change_in_a_path_above_the_stack_folder(repo: Repo, tmp_path: Path) -> None:
    _based_backend(repo, tmp_path)
    inputs = tomllib.loads(render.parts(repo.root)[".config/blueprint/step-inputs.toml"])
    assert any(fnmatchcase("tools/t.py", glob) for glob in inputs["lint-changed"])
    assert not any(glob.startswith("backend/..") for globs in inputs.values() if isinstance(globs, list) for glob in globs)


def test_spell_reads_the_declared_paths(repo: Repo) -> None:
    _repo(repo)
    assert gate_py.spell(repo.root) == 0
    repo.write("src/typo.py", "# a " + "re" + "cie" + "ve typo\n")
    assert gate_py.spell(repo.root) != 0


@pytest.mark.parametrize("command", ["lint", "lint_changed", "format_", "spell", "spell_changed"])
@pytest.mark.parametrize(
    "case",
    [
        ("", 0),
        ("warning: formatter conflict", 1),
        ("WARNING: Cannot decode file using encoding", 1),
        ("  wArN configuration incomplete", 1),
        ("Assuming the corresponding module name of package 'absent' is 'absent'.", 1),
        ("Could not parse dependency name from url https://example.invalid/pkg", 1),
        ("1 file already formatted", 0),
        ("0 errors, 0 warnings", 0),
        ('[{"message": "warning: quoted diagnostic"}]', 0),
        ("src/warn.py:1: warning: source finding", 0),
        ("warnings: 0", 0),
        ("warning_count = 0", 0),
        ("Assuming the corresponding module namespace is available", 0),
        ("Could not parse dependency name from urlencoded input", 0),
    ],
)
@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_gate_refuses_tool_warnings_even_with_a_zero_exit_and_keeps_output(
    repo: Repo, capfd: pytest.CaptureFixture[str], command: str, case: tuple[str, int], stream: str
) -> None:
    warning, status = case
    _repo(repo)
    script = (
        "import sys\n"
        "if 'check' in sys.argv and 'format' not in sys.argv:\n"
        "    sys.stdout.write('[]')\n"
        "else:\n"
        "    sys.stdout.write('tool output retained\\n')\n"
        "    sys.stderr.write('tool diagnostic retained\\n')\n"
        f"    sys.{stream}.write({warning + chr(10)!r})\n"
    )
    repo.write("ruff.py", script)
    repo.write("codespell_lib.py", script)
    result = getattr(gate_py, command)(repo.root)
    assert result == status
    captured = capfd.readouterr()
    assert "tool output retained" in captured.out
    assert "tool diagnostic retained" in captured.err
    if status:
        assert warning in captured.out + captured.err
        assert "a warning fails the run" in captured.err
    else:
        assert "a warning fails the run" not in captured.err


def test_a_test_repo_does_not_inherit_the_developers_blueprint_timeout(monkeypatch: pytest.MonkeyPatch, repo: Repo) -> None:
    monkeypatch.setenv("BLUEPRINT_TIMEOUT", "600")
    from blueprint.testing import Repo as TestRepo  # noqa: PLC0415

    assert "BLUEPRINT_TIMEOUT" not in TestRepo(repo.root, repo.bin_dir).env


def test_the_cli_exposes_the_steps(repo: Repo) -> None:
    _repo(repo)
    assert main(["gate", "format", "--repo", str(repo.root)]) == 0
    assert main(["gate", "lint", "--repo", str(repo.root)]) == 0


@pytest.mark.parametrize("spelling", [".", "./", "./src", "src/", "src//", "./src/"])
def test_a_lint_path_spelled_any_way_matches_the_files_it_names(repo: Repo, spelling: str) -> None:
    import fnmatch  # noqa: PLC0415

    (repo.root / "src").mkdir(exist_ok=True)
    globs = gate_py._globs(repo.root, [spelling])
    wanted = "a.py" if spelling in {".", "./"} else "src/a.py"
    assert any(fnmatch.fnmatchcase(wanted, g) for g in globs)
    assert not any(fnmatch.fnmatchcase("other/a.py", g) for g in globs) or spelling in {".", "./"}


@pytest.mark.parametrize(("path", "roots", "under"), [
    ("a.py", ["."], True), ("src/a.py", ["./src"], True), ("src/a.py", ["src/"], True), ("srcx/a.py", ["src"], False),
    ("a.py", [], True), ("tools/a.py", ["src", "tools/a.py"], True), ("b/a.py", ["src"], False),
])  # fmt: skip
def test_under_is_one_reading_for_the_hook_and_the_audit(path: str, roots: list[str], under: bool) -> None:
    assert gate_py.under(path, roots) is under


def test_fix_touches_only_changed_files_and_names_each(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo(repo)
    repo.write("src/messy.py", "import os\nx=1\n")
    repo.write("src/other.py", "y=2\n")
    monkeypatch.setattr(gate_py, "changed", lambda *_a, **_k: ["src/messy.py"])
    monkeypatch.setattr(gate_fix, "_has_base", lambda _repo: True)
    assert gate_fix.fix(repo.root) == 0
    out = capsys.readouterr().out
    assert "fixed src/messy.py" in out
    assert "other.py" not in out
    assert (repo.root / "src" / "messy.py").read_text() == "x = 1\n"
    assert (repo.root / "src" / "other.py").read_text() == "y=2\n"


def test_fix_refuses_to_widen_when_the_changed_files_cannot_be_told(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _repo(repo)
    repo.write("src/messy.py", "x=1\n")
    assert gate_fix.fix(repo.root) == 1
    assert "nothing touched" in capsys.readouterr().out
    assert (repo.root / "src" / "messy.py").read_text() == "x=1\n"


def test_fix_says_so_when_nothing_changed(repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    _repo(repo)
    monkeypatch.setattr(gate_py, "changed", lambda *_a, **_k: [])
    monkeypatch.setattr(gate_fix, "_has_base", lambda _repo: True)
    assert gate_fix.fix(repo.root) == 0
    assert "nothing touched" in capsys.readouterr().out


def test_a_file_the_codespell_config_skips_stays_skipped_when_it_is_named_as_a_changed_file(repo: Repo, tmp_path: Path) -> None:
    repo.write("backend/.codespellrc", "[codespell]\nskip = */ui/*,frontend\n")
    backend = _based_backend(repo, tmp_path)
    typo = "x = 1  # a " + "re" + "cie" + "ve typo\n"
    repo.write("backend/ui/app.py", typo)
    repo.write("frontend/b.py", typo)
    assert gate_py.spell_changed(backend) == 0
    repo.write("tools/t.py", typo)
    assert gate_py.spell_changed(backend) != 0


def test_fix_runs_on_a_branch_with_no_upstream_against_the_default_branch(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _repo(repo)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "base")
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("src/messy.py", "import os\nx=1\n")
    assert gate_fix.fix(repo.root) == 0
    assert "fixed src/messy.py" in capsys.readouterr().out
