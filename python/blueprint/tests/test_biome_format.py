from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import pytest
from any_proc.testing import runnable_tool
from blueprint.model import Context
from blueprint.profile import detect, load_state
from blueprint.stacks.node import biome_format
from blueprint.tools import Covered
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools

from blueprint import hidden_files_fix, status

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_LAID_OUT = '{\n  "files": {\n    "includes": ["dev/**", "tests/**", "src/**"]\n  }\n}\n'
pytestmark = pytest.mark.usefixtures("_the_cli_runs_with_the_repos_fake_tools")


@pytest.fixture
def ui_repo(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Repo:
    audit_checks(monkeypatch, "stack.hidden-files")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write("ui/package.json", '{"name": "ui"}')
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", '{\n  "files": {\n    "includes": ["src/**"]\n  }\n}\n')
    repo.write("ui/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    for path in ("src/a.ts", "dev/server.mjs", "tests/a_checks.mjs", "tests/b_checks.mjs"):
        repo.write(f"ui/{path}", "export {}\n")
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    repo.commit()
    return repo


@pytest.fixture
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


def _fake_pnpm(repo: Repo, *, fmt: str) -> Path:
    log = repo.bin_dir / "pnpm.log"
    script = repo.bin_dir / "pnpm"
    body = f'#!/bin/sh\necho "$PWD $*" >> \'{log}\'\nfor last; do :; done\nif [ "$3" = format ]; then\n{fmt}\nfi\nexit 0\n'
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return log


def _apply_all(repo: Repo, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[str]]:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert any(row_id == "stack.hidden-files" for row_id, _ in found.diffs)
    capsys.readouterr()
    code = status.apply(repo.root, repo.env, found.digest)
    return code, capsys.readouterr().out.splitlines()


def _format_calls(log: Path) -> list[str]:
    return [ln for ln in log.read_text(encoding="utf-8").splitlines() if " exec biome format " in ln]


@pytest.mark.parametrize("config", ["biome.json", "biome.jsonc"])
def test_a_layout_biome_chose_is_kept_and_nothing_plans_to_rewrite_it(
    ui_repo: Repo, capsys: pytest.CaptureFixture[str], config: str
) -> None:
    repo = ui_repo
    if config != "biome.jsonc":
        (repo.root / "ui/biome.jsonc").rename(repo.root / "ui" / config)
        repo.commit()
    log = _fake_pnpm(repo, fmt=f"    printf '%s' '{_LAID_OUT}' > \"$last\"")
    _, lines = _apply_all(repo, capsys)
    assert (repo.root / "ui" / config).read_text(encoding="utf-8") == _LAID_OUT
    assert len(_format_calls(log)) == 1
    assert hidden_files_fix.edits(repo.root) == {}
    (call,) = _format_calls(log)
    assert call.endswith(f"/ui exec biome format --write {config}")
    assert f"apply: ui/{config} formatted by the repo's Biome" in lines
    (said,) = (ln for ln in lines if "newly covered" in ln)
    assert "lint clean" in said
    assert "biome check --write" not in "\n".join(lines)


def test_biome_that_cannot_run_is_not_checked_with_the_exact_command(ui_repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo = ui_repo
    _fake_pnpm(repo, fmt="    echo 'Command \"biome\" not found' >&2; exit 1")
    code, lines = _apply_all(repo, capsys)
    said = next(ln for ln in lines if "not checked against Biome's format" in ln)
    assert "run `cd ui && pnpm exec biome format --write biome.jsonc`, then `just check`" in said
    assert "formatted by the repo's Biome" not in "\n".join(lines)
    assert "not formatted by Biome" in lines[-1]
    assert code != 0


def test_no_package_runner_on_the_path_is_not_checked_with_the_command(ui_repo: Repo, tmp_path: Path) -> None:
    repo = ui_repo
    empty = tmp_path / "empty"
    empty.mkdir()
    state = load_state(repo.root)
    ctx = Context(repo=repo.root, profile=detect(repo.root, state), settings=state.settings, env={"PATH": str(empty)})
    lines, note = biome_format.settle(ctx, (Covered("biome", "ui", ("biome.jsonc",)),))
    assert "pnpm is not on PATH" in lines[0]
    assert "`cd ui && pnpm exec biome format --write biome.jsonc`" in lines[0]
    assert note == "ui/biome.jsonc not formatted by Biome"


@pytest.mark.parametrize(("folder", "name"), [(".", ".config/blueprint/biome.base.json"), ("ui", "../.config/blueprint/biome.base.json")])
def test_apply_leaves_rendered_files_out_of_config_formatting(ui_repo: Repo, folder: str, name: str) -> None:
    repo = ui_repo
    log = _fake_pnpm(repo, fmt='    echo changed > "$last"')
    before = '{"formatter":{"lineWidth":140}}\n'
    path = repo.write(".config/blueprint/biome.base.json", before)
    state = load_state(repo.root)
    ctx = Context(repo=repo.root, profile=detect(repo.root, state), env=repo.env)
    assert biome_format.settle(ctx, (Covered("biome", folder, (name,)),)) == ([], "")
    assert path.read_text() == before
    assert not log.exists()


def _real_biome() -> str | None:
    return runnable_tool(os.environ.get("BLUEPRINT_REAL_BIOME") or "biome")


@pytest.mark.skipif(
    _real_biome() is None, reason="no real Biome offline: set BLUEPRINT_REAL_BIOME to a biome binary (nothing is installed)"
)
def test_real_biome_lays_out_the_long_array_it_would_accept(ui_repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo = ui_repo
    long = '["src/**", "!src/generated/api", "!src/generated/schemas", "!src/vendor/legacy"]'
    repo.write("ui/biome.jsonc", f'{{\n  "files": {{\n    "includes": {long}\n  }}\n}}\n')
    repo.commit()
    real = _real_biome()
    pnpm = repo.bin_dir / "pnpm"
    pnpm.write_text(f'#!/bin/sh\nshift 2\nexec "{real}" "$@" --colors=off\n', encoding="utf-8")
    pnpm.chmod(0o755)
    _, lines = _apply_all(repo, capsys)
    assert "apply: ui/biome.jsonc formatted by the repo's Biome" in lines
    after = (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert "dev/**" in after
    checked = subprocess.run([str(real), "format", "biome.jsonc"], cwd=repo.root / "ui", capture_output=True, text=True, check=False)
    assert checked.returncode == 0, checked.stdout + checked.stderr
