"""`blueprint apply`: a failing role row's install fix, shown as a diff first, applied only on the owner's yes (ADR 0042)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest  # noqa: TC002 -- the monkeypatch fixture type
from blueprint import apply, status
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from collections.abc import Mapping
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
    """A node project whose tests are `node --test` and which has no coverage tool."""
    repo.write("package.json", json.dumps(_PACKAGE))
    repo.write("pnpm-lock.yaml", "lockfileVersion: 9\n")
    repo.write("justfile", "check:\n\tpnpm test\n")


def _row(repo: Repo) -> Verdict:
    return next(r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


class _FakePnpm:
    """Stands in for `pnpm add -D -E c8`: records the call and writes the dependency the way pnpm would."""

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


def test_a_node_project_with_no_coverage_tool_fails_the_coverage_row(repo: Repo) -> None:
    _node_script_project(repo)
    assert _row(repo) in {Verdict.FAILING, Verdict.NOT_SET_UP}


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


def test_a_row_that_already_passes_has_nothing_to_apply(repo: Repo) -> None:
    _node_script_project(repo)
    apply.apply(repo.root, _ROW, yes=True, runner=_FakePnpm(repo.root), env=repo.env)
    again = apply.apply(repo.root, _ROW, yes=True, runner=_FakePnpm(repo.root), env=repo.env)
    assert again.applied is False
    assert again.diff == ""


def test_a_row_with_no_applicable_fix_says_so(repo: Repo) -> None:
    _node_script_project(repo)
    result = apply.apply(repo.root, "stack.node.spelling", yes=True, runner=_FakePnpm(repo.root), env=repo.env)
    assert result.applied is False
    assert "no fix Blueprint can apply" in result.message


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
    _node_script_project(repo)
    repo.commit()
    seen: list[str] = []

    def fake(root: Path, row_id: str, *, yes: bool, env: Mapping[str, str]) -> apply.Result:
        seen.append(row_id)
        return apply.Result(applied=yes, message="applied")

    monkeypatch.setattr(status.row_fixes, "apply", fake)
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    digest = status.build(repo.root, repo.env, planned.run, planned.fixable).digest
    assert status.apply(repo.root, repo.env, digest) in {0, 1}
    assert _ROW in seen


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
    """Stands in for pnpm: `remove` drops the named dependencies, `add` writes @biomejs/biome."""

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


def test_eslint_and_prettier_fail_the_biome_row(repo: Repo) -> None:
    _eslint_prettier_project(repo)
    assert _biome_row(repo) is Verdict.FAILING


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
