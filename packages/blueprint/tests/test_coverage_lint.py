"""After a fix widens what the linters read, apply runs the gate's lint over the newly covered files and says what it found.

Run 6 (fda-docs-agent): the hidden-files fix added `dev/` and `tests/` to Biome's `includes`; `just check` then failed with 16 errors
in code never linted before, and apply said "applied, 3 rows left" with nothing about it.
"""

from __future__ import annotations

import dataclasses
import re
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import coverage_lint, hidden_files_fix, status
from blueprint.model import REGISTRY, Context, Finding, passing
from blueprint.profile import detect, load_state
from blueprint.tools import Covered

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from blueprint.testing import Repo

_BIOME = '{\n  "files": {\n    "includes": ["src/**"]\n  }\n}\n'
_RED = (
    "::error title=lint/style/useConst,file=dev/server.mjs,line=1,col=1::use const\n"
    "::error title=lint/suspicious/noDoubleEquals,file=tests/a_checks.mjs,line=4,col=9::use ===\n"
    "::warning title=lint/style/noVar,file=tests/a_checks.mjs,line=2,col=1::use let\n"
    "::notice title=lint/nursery/x,file=tests/b_checks.mjs,line=2,col=1::an info never fails the gate\n"
)


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)  # the test's own `monkeypatch`: one undo order for every patch of `run_process`


@pytest.fixture(autouse=True)
def _registry() -> Generator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


def _fresh_clone_passes() -> None:
    def judge(_ctx: Context) -> Finding:
        return passing("a fresh clone passes")

    index = next(i for i, chk in enumerate(REGISTRY) if chk.id == "gate.clean-clone")
    REGISTRY[index] = dataclasses.replace(REGISTRY[index], run=judge)


def _ui(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write("ui/package.json", '{"name": "ui"}')
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", _BIOME)
    repo.write("ui/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    for path in ("src/a.ts", "dev/server.mjs", "tests/a_checks.mjs", "tests/b_checks.mjs"):
        repo.write(f"ui/{path}", "export {}\n")
    repo.commit()


def _pnpm(repo: Repo, *, out: str, code: int) -> Path:
    """A `pnpm` that logs its directory and arguments, prints `out` and exits `code`."""
    log = repo.bin_dir / "pnpm.log"
    script = repo.bin_dir / "pnpm"
    script.write_text(f"#!/bin/sh\necho \"$PWD $*\" >> '{log}'\ncat <<'EOF'\n{out}EOF\nexit {code}\n", encoding="utf-8")
    script.chmod(0o755)
    return log


def _apply(repo: Repo, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[str]]:
    _fresh_clone_passes()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert any(row_id == "stack.hidden-files" for row_id, _ in found.diffs)
    capsys.readouterr()
    code = status.apply(repo.root, repo.env, found.digest)
    out = capsys.readouterr()
    print(out.err)
    return code, out.out.splitlines()


def test_a_red_lint_on_the_widened_folders_is_a_card_with_the_autofix_and_a_waiver(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _ui(repo)
    log = _pnpm(repo, out=_RED, code=1)
    code, lines = _apply(repo, capsys)
    text = "\n".join(lines)
    assert "3 errors in 2 files" in text  # two errors and a warning (the gate fails warnings too); the info is not counted
    assert "pnpm exec biome check --write dev tests" in text  # the safe autofix, over the newly covered folders only
    assert "until = 20" in text  # the waiver alternative carries an expiry
    assert ".config/hidden-files/allow.toml" in text
    assert re.search(r'"ui/dev/\*" = ', text)
    ran = log.read_text(encoding="utf-8").splitlines()
    assert any(line.endswith("/ui exec biome ci --error-on-warnings --reporter=github dev tests") for line in ran)  # not the whole folder
    assert lines[-1].startswith("apply: applied, ")
    assert "nothing left" not in lines[-1]
    assert "lint" in lines[-1]
    assert code != 0


def test_a_green_lint_on_the_widened_folders_is_one_line_and_changes_nothing_else(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _ui(repo)
    _pnpm(repo, out="", code=0)
    _, lines = _apply(repo, capsys)
    (said,) = (ln for ln in lines if "newly covered" in ln)
    assert "lint clean" in said
    assert "biome check --write" not in "\n".join(lines)


def test_a_lint_that_could_not_run_is_not_checked_with_the_install_fix_never_green(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _ui(repo)
    _pnpm(repo, out='Command "biome" not found\n', code=1)  # no node_modules: the gate's own first step is the install
    code, lines = _apply(repo, capsys)
    text = "\n".join(lines)
    assert "not checked" in text
    assert "pnpm install --frozen-lockfile" in text
    assert "lint clean" not in text
    assert "nothing left" not in lines[-1]
    assert code != 0


def test_a_tool_missing_from_the_path_is_not_checked_and_says_how_to_install_it(repo: Repo, tmp_path: Path) -> None:
    _ui(repo)
    empty = tmp_path / "empty"
    empty.mkdir()
    state = load_state(repo.root)
    ctx = Context(repo=repo.root, profile=detect(repo.root, state), settings=state.settings, env={"PATH": str(empty)})
    outcome = coverage_lint.check(ctx, (Covered("biome", "ui", ("dev", "tests")),), date(2026, 12, 20))
    assert outcome.kind == "not-checked"
    assert "pnpm" in outcome.text
    assert "pnpm install --frozen-lockfile" in outcome.text


def test_the_covered_paths_are_read_before_the_fix_writes(repo: Repo) -> None:
    _ui(repo)
    (found,) = hidden_files_fix.covered(repo.root)
    assert (found.tool, found.folder) == ("biome", "ui")
    assert set(found.paths) == {"dev", "tests"}


def test_a_ruff_exclude_the_fix_drops_makes_its_node_folder_python_covered(repo: Repo) -> None:
    repo.write(
        "backend/pyproject.toml",
        '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n[tool.ruff]\nextend-exclude = ["../frontend"]\n',
    )
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/x/__init__.py", "")
    repo.write("frontend/package.json", "{}\n")
    repo.write("frontend/build_stamp.py", "")
    repo.declare_module("frontend")
    repo.commit()
    (found,) = hidden_files_fix.covered(repo.root)
    assert (found.tool, found.folder, found.paths) == ("ruff", "backend", ("../frontend/build_stamp.py",))


def test_a_path_the_owner_allowed_with_a_reason_is_not_widened_again_by_the_next_apply(repo: Repo) -> None:
    """The waiver alternative of the card must hold: an allow entry for `ui/dev/*` stops the fix from putting `dev/**` back."""
    _ui(repo)
    repo.write(
        ".config/hidden-files/allow.toml", '[allow]\n"ui/dev/*" = { reason = "dev server, linted by its own job", until = 2027-02-18 }\n'
    )
    repo.commit()
    (found,) = hidden_files_fix.covered(repo.root)
    assert set(found.paths) == {"tests"}
    edit = hidden_files_fix.edits(repo.root)["ui/biome.jsonc"]
    widened = edit((repo.root / "ui/biome.jsonc").read_text(encoding="utf-8"))
    assert '"tests/**"' in widened
    assert '"dev/**"' not in widened


def test_a_ruff_lint_of_newly_covered_paths_runs_from_the_repo_not_from_the_process_cwd(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # shelf-nbmm.202: `--project backend` run inside backend/ (or from another checkout) was no folder.
    repo.write("backend/pyproject.toml", '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.commit()
    script = repo.bin_dir / "uv"
    gone = 'echo "error: Project directory $4 does not exist" >&2; exit 2'
    script.write_text(f'#!/bin/sh\n[ "$4" = "." ] || [ -d "$4" ] || {{ {gone}; }}\nexit 0\n')
    script.chmod(0o755)
    elsewhere = tmp_path / "scratch-checkout"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    state = load_state(repo.root)
    ctx = Context(repo=repo.root, profile=detect(repo.root, state), settings=state.settings, env=repo.env)
    outcome = coverage_lint.check(ctx, (Covered("ruff", "backend", ("src",)),), date(2026, 12, 20))
    assert outcome.kind == "clean", outcome.text
