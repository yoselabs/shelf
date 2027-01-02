from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.stacks.node import node_lint
from blueprint.stacks.node.testing import node_workspace
from blueprint.testing import run_cli
from hypothesis import given, settings
from hypothesis import strategies as st
from python.blueprint.tests.apply_plan_support import audit_checks
from stream_proc.testing import popen_from_run

from blueprint import approvals, findings, findings_baseline, floor, floor_adoption, gate_py, render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_PYPROJECT = (
    '[project]\nname = "c"\nversion = "0.1.0"\n\n[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
    '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'
)
_CLEAN = "from __future__ import annotations\n\nimport sys\n\nsys.stdout.write('')\n".replace("'", '"')
_UNUSED = 'from __future__ import annotations\n\nimport os\nimport sys\n\nsys.stdout.write("")\n'
_TWICE = 'from __future__ import annotations\n\nimport os\nimport re\nimport sys\n\nsys.stdout.write("")\n'
_APP = "src/c/app.py"


def _based(repo: Repo, code: str, record: str | None = None) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("src/c/__init__.py", "")
    repo.write(_APP, code)
    if record is not None:
        repo.write(findings.RECORD, record)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")


def _gate(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return run_cli(["gate", *args, "--repo", str(repo.root)])


def _record(repo: Repo) -> dict[str, int]:
    record: dict[str, int] = json.loads((repo.root / findings.RECORD).read_text())
    return record


@pytest.mark.parametrize(("tool", "refusal"), [("tsc", "missing"), ("biome", "failed"), ("biome", "parse")])
def test_apply_preserves_findings_of_an_unjudged_part(repo: Repo, monkeypatch: pytest.MonkeyPatch, tool: str, refusal: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.fake_tool(repo.bin_dir / "tsc", "")
    repo.fake_tool(repo.bin_dir / "biome", '{"diagnostics":[]}')
    path = "frontend/e2e/steps/world.ts"
    repo.write(path, "export const world = 1;\n")
    rule = "TS2379" if tool == "tsc" else "suspicious/noExplicitAny"
    key = f"{tool}:{rule} {path}"
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    (repo.bin_dir / "pnpm").write_text(
        f"#!{os.sys.executable}\nimport json, pathlib, sys\n"
        "e2e = pathlib.Path.cwd().name == 'e2e'\n"
        f"if sys.argv[2] == {tool!r} and e2e:\n"
        + (
            "    print('steps/world.ts(1,1): error TS2379: frozen finding'); sys.exit(1)\n"
            if tool == "tsc"
            else "    if pathlib.Path('cannot-lint').exists():\n"
            "        if pathlib.Path('cannot-lint').read_text() != 'parse': print('lint cannot run', file=sys.stderr); sys.exit(2)\n"
            "        print(json.dumps({'diagnostics':[{'category':'parse','location':{'path':'steps/world.ts'}}]})); sys.exit(1)\n"
            "    diagnostic = {'category':'lint/suspicious/noExplicitAny','location':{'path':'steps/world.ts'},'message':'frozen'}\n"
            "    print(json.dumps({'diagnostics':[diagnostic]})); sys.exit(1)\n"
        )
        + "print('{\"diagnostics\":[]}' if 'biome' in sys.argv else '')\n"
    )
    monkeypatch.setenv("PATH", repo.env["PATH"])
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert findings_baseline.baseline(repo.root, lock_it=True) == 0
    assert _record(repo)[key] == 1
    if tool == "biome":
        repo.write("frontend/e2e/cannot-lint", refusal)
    else:
        (repo.root / "frontend/e2e/tsconfig.json").unlink()
    before = (repo.root / findings.RECORD).read_bytes()
    floor_adoption.remove_unused(repo.root, approvals.local_today(), repo.env)
    assert (repo.root / findings.RECORD).read_bytes() == before
    if tool == "tsc":
        repo.write("frontend/e2e/tsconfig.json", '{"include":["**/*.ts"]}')
        assert node_lint.types(repo.root, repo.root / "frontend/e2e") == 0


@pytest.mark.parametrize("change", ["fixtures", "push", "record-grown"])
def test_gate_lower_removes_sample_counts_for_every_tool(repo: Repo, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
    samples = ["evals/skills/fixtures/x.py", "tests/fixtures/x.py", "backend/tests/fixtures/x.py"]
    held = {f"{tool}:rule {path}": 3 for tool in ("ruff", "pyrefly", "biome", "tsc", "shellcheck", "comments") for path in samples}
    real = {f"ruff:F401 {_APP}": 1, "pyrefly:rule src/fixtures/x.py": 2, "pyrefly:rule other/tests/fixtures/x.py": 2}
    _based(repo, _UNUSED, record=json.dumps(held | real))
    repo.write("backend/pyproject.toml", '[project]\nname = "backend"\nversion = "0"\n')
    for path in [*samples, "src/fixtures/x.py", "other/tests/fixtures/x.py"]:
        repo.write(path, _CLEAN)
    if change == "push":
        monkeypatch.setenv("PRE_COMMIT_TO_REF", "refs/heads/main")
    elif change == "record-grown":
        repo.write(findings.RECORD, json.dumps(held | real | {"pyrefly:rule src/fixtures/x.py": 3}))
    before = (repo.root / findings.RECORD).read_bytes()
    result = _gate(repo, "lower")
    assert result.returncode == 0, result.stdout + result.stderr
    if change != "fixtures":
        assert (repo.root / findings.RECORD).read_bytes() == before
    else:
        assert _record(repo) == real
        found = findings.Found(
            "pyrefly", {("pyrefly:rule", path): ("one", "two") for path in ("src/fixtures/x.py", "other/tests/fixtures/x.py")}
        )
        assert findings.judge(repo.root, found, None) == 0
        assert _gate(repo, "lower").stdout == ""


@pytest.mark.parametrize("change", ["fallen", "removed", "added", "grown", "moved", "push"])
def test_gate_lowers_ruff_only_without_accepting_regressions(repo: Repo, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    monkeypatch.delenv("PRE_COMMIT_TO_REF", raising=False)
    _based(repo, _TWICE, record=f'{{"ruff:F401 {_APP}": 2}}\n')
    before = (repo.root / findings.RECORD).read_bytes()
    repo.write(_APP, _UNUSED)
    if change == "removed":
        repo.write(_APP, _CLEAN)
    elif change == "added":
        repo.write("src/c/new.py", _UNUSED)
    elif change == "grown":
        repo.write(_APP, _TWICE.replace("import re\n", "import re\nimport pathlib\n"))
    elif change == "moved":
        repo.git("mv", _APP, "src/c/moved.py")
    elif change == "push":
        monkeypatch.setenv("PRE_COMMIT_TO_REF", "refs/heads/main")
    result = _gate(repo, "lower")
    assert result.returncode == 0, result.stdout + result.stderr
    if change in {"added", "grown", "push"}:
        assert (repo.root / findings.RECORD).read_bytes() == before
        assert result.stdout == ""
        assert _gate(repo, "lint").returncode == 1
    else:
        assert list(_record(repo).values()) == ([] if change == "removed" else [1])
        assert result.stdout == f"lowered 1 counts in {findings.RECORD}: commit it with your change\n"
        assert _gate(repo, "lint").returncode == 0
        assert _gate(repo, "lower").stdout == ""


@pytest.mark.parametrize("moved", [False, True])
def test_partial_lowering_preserves_unread_files_and_other_tools(repo: Repo, *, moved: bool) -> None:
    held = {f"ruff:F401 {_APP}": 2, "ruff:F401 unread.py": 4, f"pyrefly:bad-return {_APP}": 3}
    _based(repo, _TWICE, record=json.dumps(held))
    repo.write("unread.py", _UNUSED)
    path = "src/c/moved.py" if moved else _APP
    if moved:
        repo.git("mv", _APP, path)
    found = findings.Found(findings.RUFF, {("ruff:F401", path): ("remaining",)})
    assert findings.lower_changed(repo.root, found, approvals.local_today(), [path]) == 1
    held.pop(f"ruff:F401 {_APP}")
    assert _record(repo) == {**held, f"ruff:F401 {path}": 1}


@pytest.mark.parametrize("problem", ["warning", "failed", "syntax"])
def test_an_unreliable_ruff_report_cannot_lower_the_record(repo: Repo, problem: str) -> None:
    _based(repo, _TWICE, record=f'{{"ruff:F401 {_APP}": 2}}\n')
    before = (repo.root / findings.RECORD).read_bytes()
    found = findings.Found(
        findings.RUFF,
        {("ruff:invalid-syntax", _APP): ("syntax error",)} if problem == "syntax" else {},
        warnings=("warning",) if problem == "warning" else (),
        failed="cannot read" if problem == "failed" else "",
    )
    assert findings.lower_changed(repo.root, found, approvals.local_today(), [_APP]) == 0
    assert (repo.root / findings.RECORD).read_bytes() == before


def test_a_clean_repo_needs_no_record(repo: Repo) -> None:
    _based(repo, _CLEAN)
    result = _gate(repo, "lint")
    assert result.returncode == 0, result.stdout + result.stderr


def test_what_is_there_at_adoption_is_frozen_and_one_more_fails(repo: Repo) -> None:
    _based(repo, _UNUSED)
    assert _gate(repo, "lint").returncode == 1
    locked = _gate(repo, "baseline", "--lock")
    assert locked.returncode == 0, locked.stdout + locked.stderr
    assert _record(repo)[f"ruff:F401 {_APP}"] == 1
    assert _gate(repo, "lint").returncode == 0
    repo.write(_APP, _TWICE)
    result = _gate(repo, "lint")
    assert result.returncode == 1
    assert "F401" in result.stdout
    assert _gate(repo, "baseline", "--lock").returncode == 1, "the record only shrinks"
    assert _record(repo)[f"ruff:F401 {_APP}"] == 1


def test_the_record_cannot_be_grown_by_hand_or_won_back_by_deleting_it(repo: Repo) -> None:
    _based(repo, _UNUSED, record=f'{{"ruff:F401 {_APP}": 1}}\n')
    repo.write(_APP, _TWICE)
    repo.write(findings.RECORD, f'{{"ruff:F401 {_APP}": 2}}\n')
    assert _gate(repo, "lint").returncode == 1
    (repo.root / findings.RECORD).unlink()
    assert _gate(repo, "baseline", "--lock").returncode == 1


def test_an_approved_finding_does_not_block_locking_an_unchanged_tree(repo: Repo) -> None:
    _based(repo, _TWICE, record=f'{{"ruff:F401 {_APP}": 1, "pyrefly:unused-import {_APP}": 2}}\n')
    repo.write(
        ".config/blueprint.toml",
        '[[approval]]\nrule = "ruff:F401"\nreason = "why"\ndecided_by = "owner"\ncount = 1\n'
        f'file = "{_APP}"\nconfirmed_on = {approvals.local_today()}\n',
    )
    locked = _gate(repo, "baseline", "--lock")
    assert locked.returncode == 0, locked.stdout + locked.stderr
    assert _record(repo)[f"ruff:F401 {_APP}"] == 1


def test_a_fixed_finding_is_locked_lower(repo: Repo) -> None:
    _based(repo, _UNUSED, record=f'{{"ruff:F401 {_APP}": 1}}\n')
    repo.write(_APP, _CLEAN)
    result = _gate(repo, "lint")
    assert result.returncode == 1
    assert "baseline --lock" in result.stdout + result.stderr
    assert _gate(repo, "baseline", "--lock").returncode == 0
    assert not [k for k in _record(repo) if k.startswith("ruff:")]
    assert _gate(repo, "lint").returncode == 0


def test_nested_project_lint_paths_and_baseline_agree(repo: Repo) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write("backend/pyproject.toml", _PYPROJECT.replace('".config/', '"../.config/'))
    repo.write("backend/src/c/__init__.py", "")
    repo.write("backend/tests/__init__.py", "")
    repo.write("backend/tests/_helpers.py", "")
    repo.write("ruff.toml", 'extend = ".config/blueprint/ruff.base.toml"\n')
    repo.write("tools/install.py", "value = 1\n")
    path = "backend/tests/test_app.py"
    repo.write(path, "import pytest\n\nimport c\nfrom tests import _helpers\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    whole = findings.ruff(repo.root, repo.root / "backend", gate_py.code(repo.root / "backend", "python") or [])
    changed = findings.ruff(repo.root, repo.root / "backend", ["tests/test_app.py"])
    at_root = findings.ruff(repo.root, repo.root, [path])
    assert findings.counts(at_root) == findings.counts(changed)
    assert {key: count for key, count in findings.counts(whole).items() if key[1] == path} == findings.counts(changed)
    adopted = _gate(repo, "baseline", "--lock")
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    held = _record(repo)
    held[f"ruff:I001 {path}"] = 1
    repo.write(findings.RECORD, json.dumps(held))
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    locked = _gate(repo, "baseline", "--lock")
    assert locked.returncode == 0, locked.stdout + locked.stderr
    assert f"ruff:I001 {path}" not in _record(repo)
    assert gate_py.judged_ruff(repo.root / "backend", ["tests/test_app.py"], only_these=True) == 0
    assert gate_py.judged_ruff(repo.root / "backend", gate_py.code(repo.root / "backend", "python") or [], only_these=False) == 0


def test_type_findings_are_frozen_the_same_way(repo: Repo) -> None:
    _based(repo, _CLEAN + "\n\ndef f(a):\n    return a\n")
    assert _gate(repo, "typecheck", "--scope", "all").returncode == 1
    assert _gate(repo, "baseline", "--lock").returncode == 0
    assert any(k.startswith("pyrefly:implicit-any-parameter ") for k in _record(repo))
    assert _gate(repo, "typecheck", "--scope", "all").returncode == 0


@pytest.mark.parametrize("tool", ["ruff", "pyrefly"])
@pytest.mark.parametrize("targets", [[], ["tests/fixtures/bad.py"], ["evals/x/fixtures/bad.py"]])
def test_empty_authored_file_lists_never_check_the_directory(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, tool: str, targets: list[str]
) -> None:
    repo.write("pyproject.toml", _PYPROJECT)

    def unexpected_tool(_argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        pytest.fail("an empty file list must not start a tool")

    monkeypatch.setattr(subprocess, "run", unexpected_tool)
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(unexpected_tool))
    found = (
        findings.ruff(repo.root, repo.root, targets)
        if tool == "ruff"
        else findings.pyrefly(repo.root, repo.root, targets, search_paths=["--search-path", "src"])
    )
    assert not found.lines
    assert not found.failed


@pytest.mark.parametrize("tool", ["ruff", "pyrefly"])
def test_python_reports_count_only_authored_files(repo: Repo, tool: str) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    paths = ["tests/fixtures/bad.py", "evals/x/fixtures/bad.py", "src/bad.py"]
    done = subprocess.CompletedProcess([tool], 1, stdout="", stderr="")
    found = findings.read_report(tool, repo.root, repo.root, done, lambda _out: [("rule", p, 1, "bad") for p in paths])
    assert findings.counts(found) == {(f"{tool}:rule", "src/bad.py"): 1}


@settings(derandomize=True, max_examples=50)
@given(st.text())
def test_read_report_preserves_failures_on_arbitrary_tool_output(output: str) -> None:
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        done = subprocess.CompletedProcess(["ruff"], 1, stdout=output, stderr="unreadable report")
        found = findings.read_report(findings.RUFF, folder, folder, done, findings.ruff_rows)
    assert found.tool == findings.RUFF
    assert found.failed in {"", "unreadable report"}
    assert not (found.failed and found.lines)


def test_the_commit_hook_judges_staged_files_against_the_record(repo: Repo) -> None:
    _based(repo, _UNUSED, record=f'{{"ruff:F401 {_APP}": 1}}\n')
    repo.write(_APP, _UNUSED + "\n")
    repo.write(_APP, _UNUSED.replace('("")', '(" ")'))
    repo.git("add", _APP)
    result = _gate(repo, "hook")
    assert result.returncode == 0, result.stdout + result.stderr
    repo.write(_APP, _TWICE)
    repo.git("add", _APP)
    assert _gate(repo, "hook").returncode == 1


@pytest.mark.parametrize("index_name", ["index", "commit-index"], ids=["shelf-hc8i", "shelf-hc8i-alternate-index"])
def test_a_linked_worktree_hook_keeps_the_subprojects_frozen_findings(repo: Repo, monkeypatch: pytest.MonkeyPatch, index_name: str) -> None:
    for name in tuple(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    for name, text in floor.rendered().items():
        repo.write(f"backend/{name}", text)
    repo.write("backend/pyproject.toml", _PYPROJECT)
    repo.write("backend/src/c/__init__.py", "")
    repo.write(f"backend/{_APP}", _UNUSED)
    repo.write(findings.RECORD, json.dumps({f"ruff:F401 backend/{_APP}": 1}))
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    linked = repo.root.parent / "linked"
    repo.git("worktree", "add", "--detach", str(linked))
    git_dir = (linked / ".git").read_text().strip().removeprefix("gitdir: ")
    monkeypatch.setenv("GIT_DIR", git_dir)
    monkeypatch.setenv("GIT_INDEX_FILE", str(Path(git_dir) / index_name))
    monkeypatch.chdir(linked)
    repo.git("-C", str(linked), "read-tree", "HEAD")
    changed = linked / "backend" / _APP
    changed.write_text(_UNUSED.replace('("")', '(" ")'))
    repo.git("-C", str(linked), "add", f"backend/{_APP}")
    result = run_cli(["gate", "hook"], cwd=linked)
    assert result.returncode == 0, result.stdout + result.stderr
    changed.write_text(_TWICE)
    repo.git("-C", str(linked), "add", f"backend/{_APP}")
    refused = run_cli(["gate", "hook"], cwd=linked)
    assert refused.returncode == 1, refused.stdout + refused.stderr
    assert "F401" in refused.stdout


def test_a_warning_a_tool_prints_fails_the_step(repo: Repo) -> None:
    _based(repo, _CLEAN)
    base = repo.root / ".config/blueprint/ruff.base.toml"
    base.write_text(base.read_text().replace('"D203", ', ""))
    result = _gate(repo, "lint")
    assert result.returncode == 1
    assert "warning" in (result.stdout + result.stderr).lower()


def test_a_child_ignore_adds_to_the_parents(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch, "stack.python-uv.ruff-rules-kept")
    repo.write("base.toml", '[lint]\nselect = ["ALL"]\nignore = ["B"]\n')
    repo.write("pyproject.toml", '[tool.ruff]\nextend = "base.toml"\n[tool.ruff.lint]\nignore = ["E501"]\n')
    repo.write("a.py", "")
    repo.write("uv.lock", "")
    row = next(r for r in run(repo.root, env=repo.env).rows if r.id == "stack.python-uv.ruff-rules-kept")
    assert "B023" in row.evidence
    assert row.verdict is Verdict.FAILING


def test_a_repo_on_the_floor_passes_the_config_rows(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(
        monkeypatch,
        "stack.python-uv.ruff-rules-kept",
        "stack.python-uv.pyrefly-errors",
        "stack.roles",
    )
    _based(repo, _CLEAN)
    repo.write("uv.lock", "")
    rows = {r.id: r for r in run(repo.root, env=repo.env).rows}
    for row in ("stack.python-uv.ruff-rules-kept", "stack.python-uv.pyrefly-errors"):
        assert rows[row].verdict is Verdict.PASSING, rows[row].evidence
    for role in ("linter", "types", "formatter"):
        row = rows[f"stack.python-uv.{role}"]
        assert "base.toml" not in row.evidence or row.verdict is Verdict.PASSING, row.evidence


@pytest.mark.parametrize("workspace", [False, True], ids=["standalone", "workspace"])
def test_upgrade_freezes_existing_findings_in_the_newly_covered_node_part(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, *, workspace: bool
) -> None:
    _based(repo, _CLEAN, record="{}\n")
    repo.write("pyproject.toml", _PYPROJECT.replace('version = "0.1.0"', 'version = "0.1.0"\nrequires-python = ">=3.12"'))
    for folder in ("backend", "frontend"):
        if folder == "backend":
            repo.write(f"{folder}/package.json", '{"name":"' + folder + '"}')
        repo.write(f"{folder}/tsconfig.json", "{}")
        repo.write(f"{folder}/biome.json", "{}")
        repo.write(f"{folder}/src/index.ts", "export {}\n")
        if not workspace:
            repo.write(f"{folder}/pnpm-lock.yaml", "")
    if workspace:
        repo.write("package.json", '{"private":true}')
        repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
        repo.write("pnpm-lock.yaml", "")
    repo.declare_module("backend")
    render.write(repo.root)
    debt = "src/index.ts(1,1): error TS2322: existing debt\n"
    repo.write("frontend/debt", debt)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("frontend/package.json", '{"name":"frontend"}')
    repo.declare_module("frontend")
    render.write(repo.root)
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    (repo.bin_dir / "pnpm").write_text(
        '#!/bin/sh\nif [ "$1" = install ]; then mkdir -p node_modules; exit 0; fi\n'
        'if [ "$2" = tsc ] && [ -f debt ]; then cat debt; exit 1; fi\n'
        "echo '{\"diagnostics\":[]}'\n"
    )
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert floor_adoption.remove_unused(repo.root, approvals.local_today(), repo.env) == ""
    key = "tsc:TS2322 frontend/src/index.ts"
    assert _record(repo)[key] == 1
    assert node_lint.types(repo.root, repo.root / "frontend") == 0
    fresh = repo.write("frontend/src/new.ts", "export {}\n")
    repo.write("frontend/debt", debt.replace("index.ts", "new.ts"))
    assert node_lint.types(repo.root, repo.root / "frontend") == 1
    assert _gate(repo, "baseline", "--lock").returncode == 1
    assert _record(repo) == {key: 1}
    fresh.unlink()
    repo.write("frontend/debt", debt * 2)
    assert node_lint.types(repo.root, repo.root / "frontend") == 1
    assert _gate(repo, "baseline", "--lock").returncode == 1
    assert _record(repo)[key] == 1


def test_lower_only_measures_recorded_rules_while_lint_still_checks_every_rule(repo: Repo) -> None:
    _based(repo, _UNUSED, record=json.dumps({f"ruff:F401 {_APP}": 1}))
    repo.write(_APP, _CLEAN + '\n\ndef described() -> int:\n    """lowercase sentence"""\n    return 1\n')
    measured = findings.ruff(repo.root, repo.root, [_APP], rules=("F401",))
    assert measured.failed == "", measured
    assert not measured.warnings, measured
    lowered = _gate(repo, "lower")
    assert lowered.returncode == 0, lowered.stdout + lowered.stderr
    assert _record(repo) == {}
    checked = findings.ruff(repo.root, repo.root, [_APP])
    assert any(rule.startswith("ruff:D") for rule, _ in checked.lines)


def test_recorded_rule_measurement_batches_configs_and_keeps_each_files_settings(repo: Repo) -> None:
    _based(repo, _UNUSED)
    repo.write("nested/app.py", _UNUSED)
    repo.write(
        "nested/ruff.toml",
        'extend = "../.config/blueprint/ruff.base.toml"\n[lint.per-file-ignores]\n"app.py" = ["F401"]\n',
    )
    calls: list[list[str]] = []

    def execute(folder: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return findings.run_tool(folder, argv)

    measured = findings.ruff(repo.root, repo.root, [_APP, "nested/app.py"], rules=("F401",), execute=execute)
    assert measured.failed == ""
    assert not measured.warnings
    assert set(measured.lines) == {("ruff:F401", _APP)}
    assert len(calls) == 1
