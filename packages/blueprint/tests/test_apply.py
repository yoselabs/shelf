from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import apply, runner, status
from blueprint.model import REGISTRY, Check, Sub, Verdict, failing, not_applicable, not_checked, not_set_up, passing
from blueprint.model_types import Override
from blueprint.runner import run, run_audit
from blueprint.waivers import Waiver

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from blueprint.fix import Fix
    from blueprint.model import Context, Finding, Profile
    from blueprint.profile import State
    from blueprint.tally import Run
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


@pytest.mark.parametrize(
    ("stack", "row_id"), [("node", _ROW), ("python", "agents.workspace-init-hook")], ids=["node-sub-row", "python-direct-row"]
)
def test_apply_judges_each_fix_with_only_its_registered_function(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, stack: str, row_id: str
) -> None:
    if stack == "node":
        _node_script_project(repo)
    else:
        repo.write("pyproject.toml", '[project]\nname = "sample"\nversion = "0"\n')
        repo.write("uv.lock", "version = 1\n")
    today = date(2026, 12, 28)
    owner = next(check for check in REGISTRY if check.fix is not None and (check.id == row_id or row_id in check.fix_rows))
    baseline = run_audit(repo.root, concern=owner.concern, env=repo.env, today=today, skip=frozenset({"gate.clean-clone"}))
    judged: list[str] = []
    observed: list[Run] = []

    def counted(check: Check) -> Check:
        def counting(ctx: Context) -> Finding | list[Sub]:
            judged.append(check.id)
            return check.run(ctx)

        return replace(check, run=counting)

    def audit(root: Path, *, concern: str | None, env: dict[str, str], skip: frozenset[str]) -> Run:
        result = run_audit(root, concern=concern, env=env, skip=skip, today=today)
        observed.append(result)
        return result

    def no_fix(ctx: Context) -> Fix | None:
        return None

    def fix_of(row_id: str) -> Callable[[Context], Fix | None]:
        return no_fix

    active_ids = {check.id for check in runner.active(baseline.profile, not_asked=runner.resolve(()))}
    checks = [counted(check) for check in REGISTRY]
    monkeypatch.setattr(runner, "REGISTRY", checks)
    monkeypatch.setattr(apply, "REGISTRY", checks)
    monkeypatch.setattr(apply, "run_audit", audit)
    monkeypatch.setattr(apply, "fix_of", fix_of)
    apply.apply(repo.root, row_id, yes=False, env=repo.env)
    assert len(observed) == 1
    expected = next(row for row in baseline.rows if row.id == row_id)
    actual = next(row for row in observed[0].rows if row.id == row_id)
    assert actual == expected
    assert owner.id in active_ids
    assert judged == [owner.id]


@pytest.mark.parametrize(
    ("finding", "excuse"),
    [
        (passing("passes"), "none"),
        (failing("fails", "repair"), "none"),
        (not_set_up("missing", "install"), "none"),
        (not_applicable("not needed"), "none"),
        (not_checked("cannot judge"), "none"),
        (failing("", "repair"), "none"),
        (failing("fails", "repair"), "override"),
        (failing("fails", "repair"), "expired"),
        (failing("fails", "repair"), "scoped"),
        (failing("fails", "repair"), "waiver"),
        (failing("fails", "repair"), "other-project"),
        (failing("fails", "repair"), "disabled"),
        (failing("fails", "repair"), "inapplicable"),
        (failing("fails", "repair"), "crashed"),
        (not_checked("cannot judge"), "waiver"),
    ],
    ids=[
        "passing",
        "failing",
        "not-set-up",
        "not-applicable",
        "not-checked",
        "empty-evidence",
        "override",
        "expired-override",
        "scoped-override",
        "waiver",
        "other-project",
        "disabled",
        "inapplicable",
        "crashed",
        "not-checked-waiver",
    ],
)
def test_apply_preserves_project_exceptions_and_refusals(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, finding: Finding, excuse: str
) -> None:
    _node_script_project(repo)
    today = date(2026, 12, 28)
    state = runner.load_state(repo.root, today)
    project = "elsewhere" if excuse == "other-project" else "."
    override = Override(
        _ROW,
        "accepted exception",
        scope="package.json" if excuse == "scoped" else "",
        expires=date(2026, 12, 27) if excuse == "expired" else date(2027, 1, 1),
        project=project,
    )
    state = replace(
        state,
        overrides=(override,) if excuse in {"override", "expired", "scoped", "other-project"} else (),
        waivers=(Waiver(_ROW, "repair later", date(2027, 1, 1), project=project),) if excuse == "waiver" else (),
        plugins=(("node", False),) if excuse == "disabled" else (),
    )
    calls: list[str] = []

    def target(ctx: Context) -> list[Sub]:
        calls.append("target")
        if excuse == "crashed":
            message = "the producing function crashed"
            raise ValueError(message)
        found = passing("scoped exception") if excuse == "scoped" and ctx.excused(_ROW, "package.json") else finding
        return [Sub("stack/node", _ROW, "coverage", found)]

    def sibling(ctx: Context) -> Finding:
        calls.append("sibling")
        message = "another registered function crashed"
        raise ValueError(message)

    def applies(profile: Profile) -> bool:
        return excuse != "inapplicable"

    def load_state(root: Path, day: date) -> State:
        return state

    owner = next(check for check in REGISTRY if _ROW in check.fix_rows)
    checks = [
        Check("stack.unrelated", "stack", "unrelated", sibling),
        replace(owner, run=target, applies=applies),
    ]
    monkeypatch.setattr(runner, "REGISTRY", checks)
    monkeypatch.setattr(apply, "REGISTRY", checks)
    monkeypatch.setattr(runner, "load_state", load_state)
    expected = run_audit(repo.root, env=repo.env, today=today)
    assert "sibling" in calls
    calls.clear()
    observed: list[Run] = []

    def audit(root: Path, *, concern: str | None, env: dict[str, str], skip: frozenset[str]) -> Run:
        result = run_audit(root, concern=concern, env=env, skip=skip, today=today)
        observed.append(result)
        return result

    monkeypatch.setattr(apply, "run_audit", audit)
    result = apply.apply(repo.root, _ROW, yes=False, env=repo.env)
    assert tuple(row for row in observed[0].rows if row.id == _ROW) == tuple(row for row in expected.rows if row.id == _ROW)
    assert "sibling" not in calls
    row = next((row for row in expected.rows if row.id == _ROW), None)
    assert bool(result.diff) == (row is not None and row.verdict.is_bad)
