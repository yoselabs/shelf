from __future__ import annotations

import subprocess
import tomllib
from datetime import date
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.stacks.node import biome_format
from blueprint.testing import run_cli
from blueprint.tools import Covered

from blueprint import (
    code_files,
    comment_ban,
    comment_sources,
    coverage_lint,
    floor_adoption,
    gate_fix,
    gate_hook,
    gate_member,
    gate_py,
    gate_types,
    import_sort,
    render,
)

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
    assert "reached=$names" in python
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

    monkeypatch.setattr(gate_py, "call_tool", lint_process)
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


def test_spelling_checks_authored_files_without_descending_into_installed_dependencies(repo: Repo) -> None:
    repo.write(".codespellrc", "[codespell]\ncheck-hidden = true\n")
    repo.write(".gitignore", "node_modules/\n.venv/\n")
    for folder in ("node_modules/tool", ".venv/lib/tool"):
        repo.write(f"{folder}/README.md", "re" + "cie" + "ve\n")
    for lock in ("pnpm-lock.yaml", "uv.lock", "mise.lock"):
        repo.write(lock, 'integrity = "sha512/re' + "cie" + 've"\n')
    repo.write("README.md", "greeting\n")
    assert gate_py.spell(repo.root) == 0
    repo.write("README.md", "re" + "cie" + "ve\n")
    assert gate_py.spell(repo.root) != 0


@pytest.mark.long
@pytest.mark.parametrize("form", ["changed", "configured-hidden"])
def test_spelling_keeps_files_under_hidden_parents(repo: Repo, tmp_path: Path, form: str) -> None:
    backend = _based_backend(repo, tmp_path)
    if form == "configured-hidden":
        repo.write("backend/.codespellrc", "[codespell]\ncheck-hidden = true\n")
    repo.write(".notes/note.md", "re" + "cie" + "ve\n")
    assert (gate_py.spell_changed(backend) if form == "changed" else gate_py.spell(backend)) != 0


@pytest.mark.parametrize(
    "case",
    [
        ("", "stdout", "lint", 0),
        ("", "stdout", "lint_changed", 0),
        ("", "stdout", "format_", 0),
        ("", "stdout", "spell", 0),
        ("", "stdout", "spell_changed", 0),
        ("warning: formatter conflict", "stdout", "lint", 1),
        ("warning: formatter conflict", "stdout", "format_", 1),
        ("warning: formatter conflict", "stdout", "spell_changed", 1),
        ("WARNING: Cannot decode file using encoding", "stderr", "lint", 1),
        ("Assuming the corresponding module name of package 'absent' is 'absent'.", "stderr", "lint", 0),
        ("Could not parse dependency name from url https://example.invalid/pkg", "stderr", "lint", 1),
    ],
)
def test_gate_refuses_tool_warnings_even_with_a_zero_exit_and_keeps_output(
    repo: Repo, capfd: pytest.CaptureFixture[str], case: tuple[str, str, str, int]
) -> None:
    warning, stream, command, expected = case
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
    assert result == expected
    captured = capfd.readouterr()
    assert "tool output retained" in captured.out
    assert "tool diagnostic retained" in captured.err
    if expected:
        assert warning in captured.out + captured.err
        assert "a warning fails the run" in captured.err


def test_a_test_repo_does_not_inherit_the_developers_blueprint_timeout(monkeypatch: pytest.MonkeyPatch, repo: Repo) -> None:
    monkeypatch.setenv("BLUEPRINT_TIMEOUT", "600")
    from blueprint.testing import Repo as TestRepo  # noqa: PLC0415

    assert "BLUEPRINT_TIMEOUT" not in TestRepo(repo.root, repo.bin_dir).env


def test_the_cli_exposes_the_steps(repo: Repo) -> None:
    _repo(repo)
    assert main(["gate", "format", "--repo", str(repo.root)]) == 0
    assert main(["gate", "lint", "--repo", str(repo.root)]) == 0


@pytest.mark.parametrize("spelling", [".", "./src"])
def test_a_lint_path_spelled_any_way_matches_the_files_it_names(repo: Repo, spelling: str) -> None:
    import fnmatch  # noqa: PLC0415

    (repo.root / "src").mkdir(exist_ok=True)
    globs = gate_py._globs(repo.root, [spelling])
    wanted = "a.py" if spelling in {".", "./"} else "src/a.py"
    assert any(fnmatch.fnmatchcase(wanted, g) for g in globs)
    assert not any(fnmatch.fnmatchcase("other/a.py", g) for g in globs) or spelling in {".", "./"}


@pytest.mark.parametrize(("path", "roots", "under"), [
    ("a.py", ["."], True),
    ("../.config/escapes.json", ["."], False),
    ("src/a.py", ["./src"], True),
    ("srcx/a.py", ["src"], False),
    ("a.py", [], True),
    ("tools/a.py", ["src", "tools/a.py"], True),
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


def test_fix_preserves_frozen_evidence(repo: Repo) -> None:
    _repo(repo)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    paths = ["evals/x/fixtures/a.py", "tests/fixtures/a.py", "src/a.py"]
    before = b"import os\nx=1\n"
    for path in paths:
        repo.write(path, before.decode())
    gate_fix.fix(repo.root)
    assert (repo.root / paths[0]).read_bytes() == before
    assert (repo.root / paths[1]).read_bytes() == before
    assert (repo.root / paths[2]).read_bytes() == b"x = 1\n"


@pytest.mark.parametrize("writer", ["format", "member-format", "adoption", "comments"])
def test_python_writers_preserve_frozen_evidence(repo: Repo, writer: str) -> None:
    _repo(repo)
    repo.write("pyproject.toml", _PYPROJECT + '\n[tool.uv.workspace]\nmembers = ["backend"]\n')
    paths = ["evals/x/fixtures/a.py", "backend/tests/fixtures/a.py", "backend/src/a.py"]
    repo.write("backend/pyproject.toml", _PYPROJECT)
    before = b"# evidence\nx=1\n"
    for path in paths:
        repo.write(path, before.decode())
    match writer:
        case "format":
            gate_py.format_(repo.root / "backend")
        case "member-format":
            gate_member.format_(repo.root, "backend")
        case "adoption":
            floor_adoption.run(repo.root, date(2026, 12, 30), repo.env)
        case "comments":
            comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
        case _:
            pytest.fail(writer)
    for path in paths[:2]:
        assert (repo.root / path).read_bytes() == before
    assert (repo.root / paths[2]).read_bytes() != before


@pytest.mark.parametrize("folder", [".", "backend"])
def test_authored_uses_only_sample_positions(repo: Repo, folder: str) -> None:
    _repo(repo)
    repo.write("backend/pyproject.toml", _PYPROJECT)
    paths = ["evals/x/fixtures/a.py", "backend/tests/fixtures/a.py", "tests/fixtures/a.py"]
    ordinary = ["src/fixtures/a.py", "tests/unit/fixtures/a.py", "testdata/a.py", "__snapshots__/a.py"]
    prefix = "../" if folder == "backend" else ""
    assert code_files.authored([prefix + p for p in paths + ordinary], repo.root / folder) == [prefix + p for p in ordinary]
    assert code_files.laid_out([prefix + p for p in paths + ordinary], repo.root / folder) == [prefix + p for p in ordinary[:2]]


def test_shared_ruff_checks_cannot_inherit_configured_fixes(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.ruff]\nfix = true\n[tool.ruff.lint]\nselect = ["F401"]\n')
    paths = ["evals/x/fixtures/a.py", "src/a.py"]
    for path in paths:
        repo.write(path, "import os\n")
    assert gate_py.judged_ruff(repo.root, paths, only_these=True) == 1
    for path in paths:
        assert (repo.root / path).read_bytes() == b"import os\n"


@pytest.mark.parametrize("tool", ["ruff", "pyrefly"])
@pytest.mark.parametrize("folder", [".", "backend"])
@pytest.mark.parametrize("path", ["evals/x/fixtures/bad.py", "tests/fixtures/bad.py"])
def test_python_judges_preserve_frozen_evidence(repo: Repo, tool: str, folder: str, path: str) -> None:
    repo.write("pyproject.toml", '[project]\nname = "root"\n')
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(prefix + "pyproject.toml", '[tool.ruff.lint]\nselect = ["F821"]\n[tool.pyrefly]\npreset = "strict"\n')
    bad = 'value: int ="wrong"\nmissing_name()\n'
    repo.write(prefix + path, bad)
    where = repo.root / folder
    if tool == "ruff":
        assert gate_py.lint(where) == 0
    else:
        assert gate_types.typecheck(where, whole=True) == 0
    repo.write(prefix + "src/bad.py", bad)
    if tool == "ruff":
        assert gate_py.lint(where) == 1
    else:
        assert gate_types.typecheck(where, whole=True) == 1


@pytest.mark.parametrize("surface", ["lint", "changed", "hook", "member-lint", "member-types", "baseline"])
def test_python_gate_surfaces_do_not_judge_frozen_files(repo: Repo, surface: str) -> None:
    config = '[tool.ruff.lint]\nselect = ["F821"]\n[tool.pyrefly]\npreset = "strict"\n'
    repo.write("pyproject.toml", config + '\n[tool.uv.workspace]\nmembers = ["backend"]\n')
    repo.write("backend/pyproject.toml", '[project]\nname = "backend"\nversion = "0"\n')
    paths = ["evals/x/fixtures/bad.py", "tests/fixtures/bad.py", "backend/tests/fixtures/bad.py"]
    bad = 'value: int = "wrong"\nmissing_name()\n'
    for path in paths:
        repo.write(path, bad)

    def judge() -> int:
        match surface:
            case "lint":
                return gate_py.lint(repo.root)
            case "changed":
                return gate_py.lint_changed(repo.root)
            case "hook":
                repo.git("add", "--", *paths)
                return run_cli(["gate", "hook", "--repo", str(repo.root)], cwd=repo.root).returncode
            case "member-lint":
                return gate_member.lint(repo.root, "backend", changed=False)
            case "member-types":
                return gate_member.typecheck(repo.root, "backend")
            case _:
                return main(["gate", "baseline", "--repo", str(repo.root)])

    assert judge() == 0
    repo.write("backend/src/bad.py", bad)
    paths.append("backend/src/bad.py")
    assert judge() == 1


@pytest.mark.parametrize("writer", ["biome-format", "biome-adoption", "import-sort", "unused-directives"])
def test_other_writers_preserve_frozen_evidence(repo: Repo, monkeypatch: pytest.MonkeyPatch, writer: str) -> None:
    _repo(repo)
    paths = ["evals/x/fixtures/a.py", "tests/fixtures/a.py", "src/a.py"]
    if writer.startswith("biome"):
        paths = [path.removesuffix(".py") + ".js" for path in paths]
    for path in paths:
        repo.write(path, "import sys\nimport os\n")
    for name in ("pnpm", "uv", "biome"):
        tool = repo.bin_dir / name
        tool.write_text('#!/bin/sh\nfor arg; do case "$arg" in *.py|*.js) printf "after\\n" > "$arg";; esac; done\n', encoding="utf-8")
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    ctx = coverage_lint.context(repo.root, repo.env)
    match writer:
        case "biome-format":
            biome_format.settle(ctx, (Covered("biome", ".", tuple(paths)),))
        case "biome-adoption":
            repo.write("package.json", '{"name":"app"}')
            repo.write("pnpm-lock.yaml", "")
            repo.write("biome.json", "{}")
            repo.declare_module(".")
            (repo.root / "node_modules").mkdir()
            floor_adoption.run(repo.root, date(2026, 12, 30), repo.env)
        case "import-sort":
            import_sort.sort(ctx, paths)
        case "unused-directives":
            floor_adoption.remove_unused(repo.root, date(2026, 12, 30), repo.env)
        case _:
            pytest.fail(writer)
    for path in paths[:2]:
        assert (repo.root / path).read_bytes() == b"import sys\nimport os\n"
    assert (repo.root / paths[2]).read_bytes() != b"import sys\nimport os\n"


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
