from __future__ import annotations

import json
import subprocess
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from blueprint.approvals import local_today
from blueprint.model import Verdict
from blueprint.runner import run, run_audit
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools
from python.blueprint.tests.test_audit_sharing import count_children
from stream_proc.testing import popen_from_run

from blueprint import apply, status

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "stack.node.coverage"
_PACKAGE = {
    "engines": {"node": ">=24"},
    "packageManager": "pnpm@10.0.0",
    "scripts": {"test": "node --test"},
    "devDependencies": {"knip": "5.0.0"},
}


def _node_script_project(repo: Repo) -> None:
    repo.write("package.json", json.dumps(_PACKAGE))
    repo.write("pnpm-lock.yaml", "lockfileVersion: 9\n")
    repo.write("justfile", "check:\n\tpnpm test\n")


def _row(repo: Repo) -> Verdict:
    return next(r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


def test_row_fix_preflight_accepts_a_symlinked_repository_root(repo: Repo) -> None:
    _node_script_project(repo)
    repo.commit()
    alias = repo.root.parent / "alias"
    alias.symlink_to(repo.root.parent, target_is_directory=True)
    assert apply.preflight(alias / repo.root.name, repo.env, [_ROW]) == ""


class _FakePnpm:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path) -> int:
        self.calls.append(argv)
        manifest = cwd / "package.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["devDependencies"]["c8"] = "10.1.3"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        return 0


def test_without_the_owners_yes_the_fix_is_a_diff_and_nothing_is_written(repo: Repo) -> None:
    _node_script_project(repo)
    before = (repo.root / "package.json").read_text(encoding="utf-8")
    pnpm = _FakePnpm(repo.root)
    shown = apply.apply(repo.root, _ROW, yes=False, runner=pnpm, env=repo.env)
    assert shown.applied is False
    assert "c8 --check-coverage --lines 80 node --test" in shown.diff
    assert "pnpm add -D -E c8" in shown.diff
    assert pnpm.calls == []
    assert (repo.root / "package.json").read_text(encoding="utf-8") == before


def test_with_the_owners_yes_c8_is_installed_and_the_row_passes(repo: Repo) -> None:
    _node_script_project(repo)
    pnpm = _FakePnpm(repo.root)
    done = apply.apply(repo.root, _ROW, yes=True, runner=pnpm, env=repo.env)
    assert done.applied is True
    assert pnpm.calls == [["pnpm", "add", "-D", "-E", "c8"]]
    manifest = json.loads((repo.root / "package.json").read_text(encoding="utf-8"))
    assert manifest["scripts"]["test"] == "c8 --check-coverage --lines 80 node --test"
    assert manifest["devDependencies"]["c8"] == "10.1.3"
    assert _row(repo) is Verdict.PASSING
    again = apply.apply(repo.root, _ROW, yes=True, runner=pnpm, env=repo.env)
    assert not again.applied
    assert again.diff == ""
    assert pnpm.calls == [["pnpm", "add", "-D", "-E", "c8"]]


def test_a_row_with_no_applicable_fix_says_so(repo: Repo) -> None:
    _node_script_project(repo)
    result = apply.apply(repo.root, "stack.node.spelling", yes=True, runner=_FakePnpm(repo.root), env=repo.env)
    assert result.applied is False
    assert "no fix Blueprint can apply" in result.message


def test_a_row_fix_does_not_probe_the_other_rows_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _node_script_project(repo)
    started = count_children(monkeypatch)
    row = next(r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)
    assert row.verdict.is_bad
    full = list(started)
    started.clear()
    pnpm = _FakePnpm(repo.root)
    shown = apply.apply(repo.root, _ROW, yes=False, runner=pnpm, env=repo.env)
    assert "pnpm add -D -E c8" in shown.diff
    assert "c8 --check-coverage --lines 80 node --test" in shown.diff
    assert not shown.applied
    assert pnpm.calls == []
    assert len(started) < len(full)


@pytest.mark.parametrize("excuse", ["override", "waiver", "plugin"])
def test_a_row_fix_respects_the_audits_excuses_and_plugin_selection(repo: Repo, excuse: str) -> None:
    _node_script_project(repo)
    today = local_today()
    until = today + timedelta(days=30)
    state = {
        "override": f'[[override]]\nid = "{_ROW}"\nreason = "owner choice"\nadr = "0001"\n',
        "waiver": f'[[tool.blueprint.waivers]]\nid = "{_ROW}"\nreason = "waiting"\nsince = {today}\nuntil = {until}\n',
        "plugin": "[plugins]\nstacks = false\n",
    }[excuse]
    repo.write(".config/blueprint.toml", state)
    rows = [r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW]
    assert not rows or not rows[0].verdict.is_bad
    before = (repo.root / "package.json").read_bytes()
    pnpm = _FakePnpm(repo.root)
    shown = apply.apply(repo.root, _ROW, yes=True, runner=pnpm, env=repo.env)
    assert not shown.applied
    assert shown.diff == ""
    assert pnpm.calls == []
    assert (repo.root / "package.json").read_bytes() == before


def test_the_fix_is_listed_in_the_plan_and_changes_its_digest(repo: Repo) -> None:
    _node_script_project(repo)
    before = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    assert any(step.startswith(f"fix {_ROW} [") for step in before.writes)
    assert "pnpm add -D -E c8" in status.text(before)
    assert "c8" not in (repo.root / "package.json").read_text(encoding="utf-8")
    repo.write("package.json", json.dumps({**_PACKAGE, "devDependencies": {"knip": "5.0.0", "c8": "10.1.3"}}))
    after = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    assert before.digest != after.digest


def test_apply_runs_the_listed_fix(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch, _ROW)
    fake_the_cli_tools(repo, monkeypatch)
    _node_script_project(repo)
    repo.commit()
    seen: list[str] = []

    def fake(root: Path, row_id: str, *, yes: bool, env: Mapping[str, str]) -> apply.Result:
        seen.append(row_id)
        return apply.Result(applied=yes, message="applied")

    monkeypatch.setattr(status.row_fixes, "apply", fake)
    verdict = status.render_verdict(repo.root, repo.env)
    planned = status.judged(repo.root, repo.env, audit=False, concern=None, verdict=verdict)
    digest = status.build(repo.root, repo.env, planned.run, planned.fixable, verdict).digest
    assert status.apply(repo.root, repo.env, digest) in {0, 1}
    assert _ROW in seen


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("kind", ["settings", "source"])
def test_full_plan_and_apply_report_frozen_setting_entries(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], kind: str, *, existing: bool
) -> None:
    audit_checks(monkeypatch, "stack.inline-escapes")
    _node_script_project(repo)
    path = "knip.json" if kind == "settings" else "testdata/runtime.py"
    repo.write(path, '{"ignore": ["historical", "historical"]}' if kind == "settings" else "value: int = 'wrong'\n")
    if existing:
        repo.write(".config/setting-ignores.json", "{}")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    entry = '"setting:knip.ignore=historical knip.json": 2' if kind == "settings" else '"source-folder testdata/runtime.py": 1'
    assert entry in status.text(found)
    capsys.readouterr()
    status.apply(repo.root, repo.env, found.digest)
    assert entry in capsys.readouterr().out


_BIOME = "tools.biome-only"
_FOREIGN = {
    "engines": {"node": ">=24"},
    "packageManager": "pnpm@10.0.0",
    "devDependencies": {"eslint": "9.0.0", "eslint-plugin-react": "7.0.0", "prettier": "3.0.0", "knip": "5.0.0"},
}


def _eslint_prettier_project(repo: Repo) -> None:
    repo.write("package.json", json.dumps(_FOREIGN))
    repo.write("pnpm-lock.yaml", "lockfileVersion: 9\n")
    repo.write("eslint.config.js", "export default []\n")
    repo.write(".prettierrc", "{}\n")


class _FakePnpmBiome:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path) -> int:
        self.calls.append(argv)
        manifest = cwd / "package.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if "remove" in argv:
            for name in argv[argv.index("remove") + 1 :]:
                data["devDependencies"].pop(name, None)
        else:
            data["devDependencies"]["@biomejs/biome"] = "2.0.0"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        return 0


def _biome_row(repo: Repo) -> Verdict:
    return next(r.verdict for r in run(repo.root, concern="tools", env=repo.env).rows if r.id == _BIOME)


def test_replacing_shows_removals_and_the_install_and_writes_nothing_without_yes(repo: Repo) -> None:
    _eslint_prettier_project(repo)
    pnpm = _FakePnpmBiome()
    shown = apply.apply(repo.root, _BIOME, yes=False, runner=pnpm, env=repo.env)
    assert "pnpm remove eslint eslint-plugin-react prettier" in shown.diff
    assert "pnpm add -D -E @biomejs/biome" in shown.diff
    assert "delete: eslint.config.js" in shown.diff
    assert "delete: .prettierrc" in shown.diff
    assert pnpm.calls == []
    assert (repo.root / "eslint.config.js").exists()


def test_replacing_with_yes_removes_the_foreign_tools_installs_biome_and_the_row_passes(repo: Repo) -> None:
    _eslint_prettier_project(repo)
    done = apply.apply(repo.root, _BIOME, yes=True, runner=_FakePnpmBiome(), env=repo.env)
    assert done.applied is True
    assert not (repo.root / "eslint.config.js").exists()
    assert not (repo.root / ".prettierrc").exists()
    assert (repo.root / "biome.json").is_file()
    deps = json.loads((repo.root / "package.json").read_text(encoding="utf-8"))["devDependencies"]
    assert set(deps) == {"knip", "@biomejs/biome"}
    assert _biome_row(repo) is Verdict.PASSING


def test_a_recipe_line_that_still_runs_the_foreign_tool_is_named_not_edited(repo: Repo) -> None:
    _eslint_prettier_project(repo)
    repo.write("justfile", "lint:\n\tpnpm exec eslint .\n")
    done = apply.apply(repo.root, _BIOME, yes=True, runner=_FakePnpmBiome(), env=repo.env)
    assert "justfile:2" in done.message
    assert "pnpm exec eslint ." in (repo.root / "justfile").read_text(encoding="utf-8")


def test_apply_installs_with_the_requested_environment_and_a_short_deadline(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _node_script_project(repo)
    calls: list[dict[str, object]] = []
    original: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run

    def installer(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if argv == ["pnpm", "add", "-D", "-E", "c8"]:
            calls.append(kwargs)
            return subprocess.CompletedProcess(argv, 0, "", "")
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", installer)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(installer))
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert len(calls) == 1
    assert calls[0]["env"] == repo.env
    assert calls[0]["timeout"] == 300
