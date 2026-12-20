"""After the hidden-files fix writes a Biome config, the repo's own Biome lays the file out (shelf-nbmm.195).

fda run 7: the fix wrote `files.includes` multi-line and Biome wanted one line; ogy run 6: one long line Biome refused. A layout guess
cannot match the tool, so apply asks it: `biome format --write <that file>`, in the node folder, through the package runner.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import tempfile
from typing import TYPE_CHECKING

import pytest
from blueprint import biome_format, hidden_files_fix, status
from blueprint.model import REGISTRY, Context, passing
from blueprint.profile import detect, load_state
from blueprint.tools import Covered

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from blueprint.testing import Repo

_LAID_OUT = '{\n  "files": {\n    "includes": ["dev/**", "tests/**", "src/**"]\n  }\n}\n'  # what a fake Biome prints, unlike apply's text
_RED = "::error title=lint/style/useConst,file=dev/server.mjs,line=1,col=1::use const\n"


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


@pytest.fixture(autouse=True)
def _registry() -> Generator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


def _fresh_clone_passes() -> None:
    index = next(i for i, chk in enumerate(REGISTRY) if chk.id == "gate.clean-clone")
    REGISTRY[index] = dataclasses.replace(REGISTRY[index], run=lambda _ctx: passing("a fresh clone passes"))


def _node_ui(repo: Repo, config: str) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write("ui/package.json", '{"name": "ui"}')
    repo.declare_module("ui")
    repo.write(f"ui/{config}", '{\n  "files": {\n    "includes": ["src/**"]\n  }\n}\n')
    repo.write("ui/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    for path in ("src/a.ts", "dev/server.mjs", "tests/a_checks.mjs"):
        repo.write(f"ui/{path}", "export {}\n")
    repo.commit()


def _fake_pnpm(repo: Repo, *, fmt: str) -> Path:
    """A `pnpm` logging `cwd args`; `biome format` runs `fmt` (a shell snippet, `$last` the file argument), `biome ci` is green."""
    log = repo.bin_dir / "pnpm.log"
    script = repo.bin_dir / "pnpm"
    body = f'#!/bin/sh\necho "$PWD $*" >> \'{log}\'\nfor last; do :; done\nif [ "$3" = format ]; then\n{fmt}\nfi\nexit 0\n'
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return log


def _apply_all(repo: Repo, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[str]]:
    _fresh_clone_passes()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert any(row_id == "stack.hidden-files" for row_id, _ in found.diffs)
    capsys.readouterr()
    code = status.apply(repo.root, repo.env, found.digest)
    return code, capsys.readouterr().out.splitlines()


def _format_calls(log: Path) -> list[str]:
    return [ln for ln in log.read_text(encoding="utf-8").splitlines() if " exec biome format " in ln]


@pytest.mark.parametrize("config", ["biome.json", "biome.jsonc"])
def test_biome_formats_exactly_the_file_the_fix_wrote_in_its_node_folder(
    repo: Repo, capsys: pytest.CaptureFixture[str], config: str
) -> None:
    _node_ui(repo, config)
    log = _fake_pnpm(repo, fmt="    :")
    _, lines = _apply_all(repo, capsys)
    (call,) = _format_calls(log)
    assert call.endswith(f"/ui exec biome format --write {config}")  # the node folder, the one file
    assert f"apply: ui/{config} formatted by the repo's Biome" in lines


def test_a_layout_biome_chose_is_kept_and_nothing_plans_to_rewrite_it(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _node_ui(repo, "biome.jsonc")
    log = _fake_pnpm(repo, fmt=f"    printf '%s' '{_LAID_OUT}' > \"$last\"")
    _apply_all(repo, capsys)
    assert (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8") == _LAID_OUT
    assert len(_format_calls(log)) == 1
    assert hidden_files_fix.edits(repo.root) == {}  # the next plan has nothing to write: no second rewrite, no second Biome call


def test_biome_that_cannot_run_is_not_checked_with_the_exact_command(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _node_ui(repo, "biome.jsonc")
    _fake_pnpm(repo, fmt="    echo 'Command \"biome\" not found' >&2; exit 1")
    code, lines = _apply_all(repo, capsys)
    said = next(ln for ln in lines if "not checked against Biome's format" in ln)
    assert "run `cd ui && pnpm exec biome format --write biome.jsonc`, then `just check`" in said
    assert "formatted by the repo's Biome" not in "\n".join(lines)
    assert "not formatted by Biome" in lines[-1]
    assert code != 0


def test_no_package_runner_on_the_path_is_not_checked_with_the_command(repo: Repo, tmp_path: Path) -> None:
    _node_ui(repo, "biome.jsonc")
    empty = tmp_path / "empty"
    empty.mkdir()
    state = load_state(repo.root)
    ctx = Context(repo=repo.root, profile=detect(repo.root, state), settings=state.settings, env={"PATH": str(empty)})
    lines, note = biome_format.settle(ctx, (Covered("biome", "ui", ("biome.jsonc",)),))
    assert "pnpm is not on PATH" in lines[0]
    assert "`cd ui && pnpm exec biome format --write biome.jsonc`" in lines[0]
    assert note == "ui/biome.jsonc not formatted by Biome"


def test_the_autofix_a_red_lint_prints_names_the_config_file_too(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    """fda: `biome check --write dev tests` skipped `biome.jsonc`, so the card's own fix left the gate red."""
    _node_ui(repo, "biome.jsonc")
    log = repo.bin_dir / "pnpm.log"
    script = repo.bin_dir / "pnpm"
    script.write_text(
        f"#!/bin/sh\necho \"$PWD $*\" >> '{log}'\n[ \"$3\" = ci ] && {{ cat <<'EOF'\n{_RED}EOF\nexit 1; }}\nexit 0\n", encoding="utf-8"
    )
    script.chmod(0o755)
    _, lines = _apply_all(repo, capsys)
    assert "pnpm exec biome check --write dev tests biome.jsonc" in "\n".join(lines)


def _real_biome() -> str | None:
    """A Biome that starts from a plain folder: a version-manager shim with no version selected there is not one."""
    found = os.environ.get("BLUEPRINT_REAL_BIOME") or shutil.which("biome")
    if found is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        started = subprocess.run([found, "--version"], cwd=folder, capture_output=True, check=False, timeout=60)
    return found if started.returncode == 0 else None


@pytest.mark.skipif(
    _real_biome() is None, reason="no real Biome offline: set BLUEPRINT_REAL_BIOME to a biome binary (nothing is installed)"
)
def test_real_biome_lays_out_the_long_array_it_would_accept(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    """The file the fix wrote passes the repo's own Biome's format check, whatever the array length (fda and ogy both)."""
    _node_ui(repo, "biome.jsonc")
    long = '["src/**", "!src/generated/api", "!src/generated/schemas", "!src/vendor/legacy"]'
    repo.write("ui/biome.jsonc", f'{{\n  "files": {{\n    "includes": {long}\n  }}\n}}\n')
    repo.commit()
    real = _real_biome()
    pnpm = repo.bin_dir / "pnpm"  # `pnpm exec biome ...` is the real binary: nothing is installed
    pnpm.write_text(f'#!/bin/sh\nshift 2\nexec "{real}" "$@" --colors=off\n', encoding="utf-8")
    pnpm.chmod(0o755)
    _, lines = _apply_all(repo, capsys)
    assert "apply: ui/biome.jsonc formatted by the repo's Biome" in lines
    after = (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert "dev/**" in after
    checked = subprocess.run([str(real), "format", "biome.jsonc"], cwd=repo.root / "ui", capture_output=True, text=True, check=False)
    assert checked.returncode == 0, checked.stdout + checked.stderr  # Biome itself accepts the layout it printed
