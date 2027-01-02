from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint.errors import BlueprintError
from blueprint.stacks.node.testing import node_workspace
from python.blueprint.tests.apply_plan_support import fake_the_cli_tools
from python.blueprint.tests.test_node_coverage_floors import install_vitest

from blueprint import (
    apply_write,
    escape_scan,
    findings,
    floor,
    node_test,
    part_checks,
    render,
    rendered_header,
    shelf_sources,
    status,
    upgrade_steps,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


_PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_SOURCE = '[tool.uv.sources]\n{name} = {{git="https://github.com/yoselabs/shelf", subdirectory="python/{name}", tag="{tag}"}}\n'
_PART = ".config/blueprint/shell.just"
_LEGACY_IMPORT = f"import '{_PART}'\n\nmine:\n    echo mine\n"


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _stale_pin_and_a_legacy_part(repo: Repo, package: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v2")
    repo.write("pyproject.toml", _PY + _SOURCE.format(name=package, tag="blueprint-v1"))
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write(_PART, "scripts:\n    echo old\n")
    repo.write("justfile", _LEGACY_IMPORT)
    repo.commit()
    repo.write("notes.txt", "the owner's untracked file\n")


def _approve(repo: Repo) -> int:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.apply(repo.root, repo.env, status.build(repo.root, repo.env, planned.run, planned.fixable).digest)


def _write_plan(repo: Repo) -> int:
    return apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({}), {}).code


def test_apply_names_an_unreadable_rendered_gate_in_one_line(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("pyproject.toml", _PY)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write("justfile", "mod missing 'absent.just'\n")
    result = apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({}), {})
    lines = capsys.readouterr().err.splitlines()
    errors = [line for line in lines if line.startswith("apply: rendered justfile cannot be read:")]
    assert len(errors) == 1
    assert "module `missing`" in errors[0]
    assert result.code == 1
    assert not result.written


@pytest.mark.parametrize(
    "settings",
    [
        ("tsconfig.json", "types", "types"),
        ("biome.json", "lint", "lint"),
        ("vitest.config.ts", "coverage minimum", ""),
        ("knip.json", "unused code", "deps"),
        (".dependency-cruiser.cjs", "architecture", "arch"),
    ],
)
def test_apply_keeps_a_workspace_with_a_part_without_its_settings(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, settings: tuple[str, str, str]
) -> None:
    missing, job, slot = settings
    repo.fake_tool(repo.bin_dir / "mise", '[{"version":"1.0.0"}]')
    install_vitest(repo, monkeypatch)
    repo.write_executable(
        "../bin/uv",
        '#!/bin/sh\ncase "$*" in\n'
        f'*"gate adopt") exec {shlex.quote(sys.executable)} -I -m blueprint gate adopt --repo "$PWD";;\n'
        '*"gate render"*) exit 0;;\n'
        'esac\ncase "$1" in lock|sync) exit 0;; esac\nexit 1\n',
    )
    node_workspace(repo)
    repo.write("pyproject.toml", _PY + _SOURCE.format(name="blueprint", tag="blueprint-v0.1.0"))
    repo.write("uv.lock", "version = 1\n")
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("tsconfig.json", '{"include":["backend/src/**/*.ts"]}\n')
    (repo.root / f"frontend/e2e/{missing}").unlink()
    repo.commit()
    result = apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({}), {})
    assert result.written, capsys.readouterr().err
    assert (repo.root / ".config/blueprint/base.just").is_file()
    assert (repo.root / "frontend/e2e/package.json").is_file()
    assert (repo.root / "frontend/e2e/src/value.ts").is_file()
    assert not (repo.root / f"frontend/e2e/{missing}").exists()
    if slot:
        assert f"\n{slot}:" not in (repo.root / ".config/blueprint/modules/e2e.just").read_text()
    rows = [row for row in part_checks.report(repo.root) if row.part.language == "node" and row.job == job]
    assert [(row.part.folder, row.state) for row in rows] == [
        ("backend", "in place"),
        ("frontend", "in place"),
        ("frontend/e2e", "missing"),
    ]
    if job == "types":
        assert "missing own TypeScript settings" in rows[-1].evidence
        owed = [row for row in part_checks.obligations(repo.root) if row.id == "stack.node.obligation.types"]
        assert [(row.project, row.finding.verdict.is_bad) for row in owed] == [
            ("backend", False),
            ("frontend", False),
            ("frontend/e2e", True),
        ]


def test_apply_repairs_input_names_after_replacing_the_rendered_step_names(repo: Repo) -> None:
    repo.write("pyproject.toml", _PY)
    repo.write("uv.lock", "version = 1\n")
    repo.write("frontend/package.json", '{"devDependencies":{"vitest":"1"}}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.write("frontend/src/owned.test.ts", 'import {test} from "vitest"; test("owned", () => {});')
    repo.declare_module("frontend")
    render.write(repo.root)
    base = repo.root / ".config/blueprint/base.just"
    body = base.read_text().partition("\n")[2].replace("frontend::test", "ui-test")
    base.write_text(rendered_header.just_parts({".config/blueprint/base.just": body})[".config/blueprint/base.just"])
    with (repo.root / "justfile").open("a") as handle:
        handle.write("\nui-test:\n    true\n")
    repo.write(".config/gate-inputs.toml", 'ui-test = ["contract/*"]\n')
    repo.commit()
    applied = apply_write.write_plan(repo.root, repo.env, frozenset(), apply_write.Changes({}), {})
    assert applied.written
    inputs = tomllib.loads((repo.root / ".config/gate-inputs.toml").read_text())
    assert inputs == {"frontend::test": ["contract/*"]}
    calls: list[list[str]] = []

    def execute(command: list[str], where: Path) -> int:
        config = where / command[command.index("--config") + 1]
        assert where == repo.root / "frontend"
        assert config.is_file()
        script = f"import config from {json.dumps(config.as_uri())}; process.stdout.write(JSON.stringify((await config({{}})).root));"
        loaded = subprocess.run(["node", "--input-type=module", "-e", script], cwd=where, capture_output=True, text=True, check=True)
        assert json.loads(loaded.stdout) == str(where)
        calls.append([*command[: command.index("--config")], *command[command.index("--config") + 2 : command.index("--reporter=default")]])
        return 7

    code = node_test.run(
        repo.root,
        "frontend",
        coverage=True,
        whole=False,
        changed=["contract/api.json"],
        execute=execute,
    )
    assert code == 7
    assert calls == [["pnpm", "exec", "vitest", "run", "--coverage", "--passWithNoTests=false"]]


def test_an_apply_that_fails_at_uv_lock_leaves_the_whole_tree_as_it_was(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    before = _tree(repo.root)
    status_before = repo.git("status", "--porcelain")

    def dead_index(argv: tuple[str, ...], **_kwargs: object) -> None:
        message = f"{' '.join(argv)}: no route to the index"
        raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", dead_index)
    assert _write_plan(repo) != 0
    assert _tree(repo.root) == before
    assert repo.git("status", "--porcelain") == status_before
    seen = capsys.readouterr()
    assert "every file is back" in seen.err
    assert "no route to the index" in seen.err
    assert "reconciled" not in seen.out + seen.err


def test_an_apply_restores_files_it_deleted_and_folders_it_made(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)

    def refuse_the_render(argv: tuple[str, ...], **_kwargs: object) -> None:
        if "gate" in argv:
            message = "the pinned blueprint cannot start"
            raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", refuse_the_render)
    before = _tree(repo.root)
    assert _write_plan(repo) == 1
    assert _tree(repo.root) == before
    assert (repo.root / _PART).is_file()
    assert "wrote" not in capsys.readouterr().out


def test_a_repo_that_pins_no_blueprint_is_not_rendered_by_a_second_engine(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda argv, **_kwargs: calls.append(argv))
    assert _approve(repo) in {0, 1}
    assert not any("gate" in argv for argv in calls)
    assert f"apply: reconciled legacy part {_PART}" in capsys.readouterr().out


_PINNED_BODY = "# by the pinned engine\n"
_PINNED_ENGINE = """#!/bin/sh
# the pinned blueprint: `uv run --frozen blueprint gate render [--check]`; its render of base.just is not the running engine's
if [ "$1" != run ]; then exit 0; fi
part=.config/blueprint/base.just
render() {{ printf '%s\\n%s\\n' '# rendered by `blueprint gate render` sha256={digest}: never edit' '# by the pinned engine'; }}
case " $* " in
*" --check "*)
    [ "$(cat $part 2>/dev/null)" = "$(render)" ] && exit 0
    echo "render: 1 difference(s) from what the blueprint renders:" >&2
    echo "  $part: differs from what the blueprint renders (never hand-edit it; put the change in your own justfile)" >&2
    echo >&2
    echo "Run \\`uv run blueprint gate render\\` and commit the result." >&2
    exit 1 ;;
*) mkdir -p .config/blueprint; render > $part ;;
esac
"""


def _pin_differs_from_the_running_engine(repo: Repo, monkeypatch: pytest.MonkeyPatch, *, pinned_tag: str = "blueprint-v1") -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    repo.write("pyproject.toml", _PY + _SOURCE.format(name="blueprint", tag=pinned_tag))
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write_executable("../bin/uv", _PINNED_ENGINE.format(digest=rendered_header.body_digest(_PINNED_BODY)))
    repo.commit()

    def run_the_stub(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        if "gate" in argv:
            subprocess.run(argv, cwd=cwd, env=upgrade_steps.process_environment(env), check=True, capture_output=True)

    monkeypatch.setattr(upgrade_steps, "run_process", run_the_stub)


def _plan(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def test_an_apply_that_moves_the_pin_also_leaves_a_plan_with_nothing_to_write(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch, pinned_tag="blueprint-v0")
    assert any("shelf pins to blueprint-v1" in step for step in _plan(repo).writes)
    assert _approve(repo) in {0, 1}
    found = _plan(repo)
    assert (found.drift, found.writes) == ((), ())
    assert "running engine" not in status.text(found).splitlines()[0]
    after_the_first = _tree(repo.root)
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    seen = capsys.readouterr()
    assert _tree(repo.root) == after_the_first
    assert "nothing to write" in seen.out
    assert "uncommitted changes" not in seen.err


@pytest.mark.parametrize("stale", ["PLC0415", "F401"])
@pytest.mark.parametrize("warning", ["", "warning: Ruff configuration is deprecated"])
def test_an_adopted_repos_pin_upgrade_removes_only_unused_directives(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], stale: str, warning: str
) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)
    repo.env["VIRTUAL_ENV"] = str(repo.root.parent / "engine-build-env")
    repo.write_executable(
        "../bin/uv",
        '#!/bin/sh\ncase "$*" in *"gate render") exit 0;; esac\n'
        '[ "$1 $2 $3 $5" = "run --offline --project ruff" ] || exit 1\n'
        'if [ -n "$VIRTUAL_ENV" ]; then\n'
        "  printf 'warning: `VIRTUAL_ENV=%s` does not match the project environment path `.venv` "
        'and will be ignored\\n\' "$VIRTUAL_ENV" >&2\n'
        "fi\n"
        f"[ -z {shlex.quote(warning)} ] || printf '%s\\n' {shlex.quote(warning)} >&2\n"
        f'shift 5\nexec {shlex.quote(sys.executable)} -m ruff "$@"\n',
    )
    repo.write(
        "pyproject.toml",
        _PY + _SOURCE.format(name="blueprint", tag="blueprint-v1") + '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n',
    )
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    before = f"import os\n\ndef load():\n    import torch  # noqa: {stale}, F401\n    return missing  # noqa: F821, {stale}\n"
    if stale == "F401":
        before = "import os\n\ndef load():\n    return missing  # noqa: F821, F401\n"
    before += f"\nvalue = 1  # noqa: {stale}\n"
    repo.write("src/app.py", before)
    repo.write(
        findings.RECORD,
        json.dumps(
            {
                "ruff:RUF100 src/app.py": 3 if stale == "PLC0415" else 2,
                "ruff:I001 src/app.py": 1,
                "ruff:F401 src/app.py": 1,
                "pyrefly:unknown-name src/app.py": 1,
            }
        ),
    )
    counts = {f"{rule} {path}": n for (rule, path), n in escape_scan.measure(repo.root, None).items()}
    repo.write(".config/escapes.json", json.dumps(counts))
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    tree = _tree(repo.root)
    assert _write_plan(repo) in {0, 1}
    said = capsys.readouterr()
    if warning:
        assert warning in said.out + said.err
        assert _tree(repo.root) == tree
        return
    assert "does not match the project environment" not in said.out + said.err
    after = (repo.root / "src/app.py").read_text()
    assert after == before.replace(f"{stale}, ", "").replace(f", {stale}", "").replace(f"  # noqa: {stale}\n", "\n")
    held = json.loads((repo.root / ".config/escapes.json").read_text())
    assert held == {f"{rule} {path}": n for (rule, path), n in escape_scan.measure(repo.root, None).items()}
    assert json.loads((repo.root / findings.RECORD).read_text()) == {
        "ruff:I001 src/app.py": 1,
        "ruff:F401 src/app.py": 1,
        "pyrefly:unknown-name src/app.py": 1,
    }


def test_apply_upgrade_removes_frozen_sample_counts(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)
    real = {"tsc:2304 src/app.ts": 1}
    repo.write("src/app.ts", "missing;\n")
    sample = "evals/skills/fixtures/x.py"
    repo.write(sample, "def f(a):\n    return a\n")
    repo.write(findings.RECORD, json.dumps(real | {f"ruff:F401 {sample}": 1, f"pyrefly:implicit-any-parameter {sample}": 3}))
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert _write_plan(repo) in {0, 1}
    recorded = json.loads((repo.root / findings.RECORD).read_text())
    assert {key: count for key, count in recorded.items() if not key.startswith("seed:")} == real
    assert any(key.startswith("seed:") for key in recorded)
    assert findings.judge(repo.root, findings.Found("tsc", {("tsc:2304", "src/app.ts"): ("missing",)}), None) == 0


def test_a_pinned_engine_that_cannot_answer_prints_its_stderr_and_the_report_exits_non_zero(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    (repo.bin_dir / "uv").write_text("#!/bin/sh\necho 'no such tag blueprint-v0' >&2\nexit 7\n")
    captured: list[status.Status] = []
    original_text = status.text

    def text(found: status.Status) -> str:
        captured.append(found)
        return original_text(found)

    monkeypatch.setattr(status, "text", text)
    code = status.command(repo.root, repo.env, audit=False, as_json_=False, concern=None, write=False)
    assert code != 0
    err = capsys.readouterr().err
    assert "no such tag blueprint-v0" in err
    assert "pinned blueprint could not judge the render (exit 7)" in err
    (found,) = captured
    assert any("base.just" in line for line in found.drift)
    first = original_text(found).splitlines()[0]
    assert first.startswith("State: ")
    assert "judged by the running engine, not the pinned one: exit 7" in first
