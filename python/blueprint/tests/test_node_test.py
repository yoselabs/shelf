from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from blueprint.stacks.node import cli_vitest
from gate_runner import Resources, workers
from gate_runner.pool_claims import PoolMeasurements, reserve
from stream_proc.testing import popen_from_run

from blueprint import node_test, protected

if TYPE_CHECKING:
    from collections.abc import Iterable

_ROOT = Path("/repo")


@pytest.mark.parametrize("whole", [False, True])
@pytest.mark.parametrize("report", [None, "invalid", {"numPassedTests": 0, "numFailedTests": 0, "numPendingTests": 1}])
def test_a_whole_run_cannot_hide_test_files_with_pass_with_no_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], report: dict[str, int] | str | None, *, whole: bool
) -> None:
    (tmp_path / "hidden.test.ts").write_text("test('broken', () => { throw Error('broken') })")
    (tmp_path / "vitest.config.ts").write_text("export default { test: { include: [], passWithNoTests: true } }")

    def vitest(cmd: list[str], cwd: Path) -> int:
        assert cwd == tmp_path
        for word in cmd:
            if word.startswith("--outputFile.json=") and report is not None:
                Path(word.partition("=")[2]).write_text(json.dumps(report) if isinstance(report, dict) else report, encoding="utf-8")
        return 0

    assert node_test.run(tmp_path, ".", coverage=False, whole=whole, changed=None, execute=vitest) == 1
    assert "test files" in capsys.readouterr().err


def test_a_whole_run_accepts_executed_tests(tmp_path: Path) -> None:
    (tmp_path / "real.spec.ts").touch()

    def passing(cmd: list[str], cwd: Path) -> int:
        assert "--passWithNoTests=false" in cmd
        report = next(word.partition("=")[2] for word in cmd if word.startswith("--outputFile.json="))
        Path(report).write_text(json.dumps({"numPassedTests": 1, "numFailedTests": 0}), encoding="utf-8")
        return 0

    assert node_test.run(tmp_path, ".", coverage=False, whole=True, changed=None, execute=passing) == 0


@pytest.mark.parametrize("test_file", [False, True])
def test_related_runs_allow_zero_matches(tmp_path: Path, *, test_file: bool) -> None:
    (tmp_path / "unrelated.ts").touch()
    if test_file:
        (tmp_path / "hidden.test.ts").touch()

    def related(cmd: list[str], cwd: Path) -> int:
        assert "related" in cmd
        assert "--passWithNoTests" in cmd
        return 0

    assert node_test.run(tmp_path, ".", coverage=False, whole=False, changed=["unrelated.ts"], execute=related) == 0


def test_whole_runs_without_test_files_allow_zero(tmp_path: Path) -> None:
    def empty(cmd: list[str], cwd: Path) -> int:
        assert "--passWithNoTests" in cmd
        return 0

    assert node_test.run(tmp_path, ".", coverage=False, whole=True, changed=None, execute=empty) == 0


@pytest.mark.parametrize("failure", [False, True])
def test_vitest_shares_the_cpu_claim_until_the_process_exits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, failure: bool) -> None:
    env = {"GATE_LEASE_ROOT": str(tmp_path / "leases")}

    monkeypatch.setattr(os, "sched_getaffinity", Mock(return_value=set(range(4))), raising=False)

    def launch(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert cmd == ["pnpm", "exec", "vitest", "run", "--passWithNoTests", "--maxWorkers=2"]
        assert len(list((tmp_path / "leases" / "pool-claims").glob("*.json"))) == 2
        child = kwargs["env"]
        assert isinstance(child, dict)
        assert child["GATE_RUNNER_POOL_CLAIM"] != parent.env["GATE_RUNNER_POOL_CLAIM"]
        if failure:
            message = "launch failed"
            raise OSError(message)
        return subprocess.CompletedProcess(cmd, 7)

    monkeypatch.setattr(subprocess, "run", Mock(side_effect=launch))
    monkeypatch.setattr(subprocess, "Popen", popen_from_run(Mock(side_effect=launch)))
    with reserve(
        Resources(4, 16), env, lambda r: workers(5000, r, cap=2), lambda line: None, measurements=PoolMeasurements(Mock(return_value=0.0))
    ) as parent:
        if failure:
            with pytest.raises(OSError, match="launch failed"):
                node_test.run(
                    tmp_path,
                    ".",
                    coverage=False,
                    whole=True,
                    changed=None,
                    execute=lambda cmd, cwd: cli_vitest.spawn(cmd, cwd, env=env, activity=Mock(return_value=0.0)),
                )
        else:
            assert (
                node_test.run(
                    tmp_path,
                    ".",
                    coverage=False,
                    whole=True,
                    changed=None,
                    execute=lambda cmd, cwd: cli_vitest.spawn(cmd, cwd, env=env, activity=Mock(return_value=0.0)),
                )
                == 7
            )
        assert len(list((tmp_path / "leases" / "pool-claims").glob("*.json"))) == 1
    assert not list((tmp_path / "leases" / "pool-claims").glob("*.json"))


def _plan(changed: Iterable[str] | None, folder: str = "ui", *, existing: Iterable[str] | None = None) -> node_test.Plan:
    kept = None if existing is None else set(existing)
    return node_test.plan(None if changed is None else list(changed), folder, exists=lambda p: kept is None or p in kept)


def test_a_source_change_runs_the_tests_related_to_it() -> None:
    plan = _plan(["ui/src/a.ts", "ui/src/b.tsx"])
    assert plan.mode == "related"
    assert plan.files == ("ui/src/a.ts", "ui/src/b.tsx")


def test_an_unknown_base_runs_every_test() -> None:
    plan = _plan(None)
    assert plan.mode == "all"
    assert "base unknown" in plan.reason


def test_a_change_to_a_manifest_lock_or_config_runs_every_test() -> None:
    for name in (
        "package.json",
        "pnpm-lock.yaml",
        "pnpm-workspace.yaml",
        ".npmrc",
        "vitest.config.ts",
        "vite.config.ts",
        "vitest.workspace.ts",
        "tsconfig.json",
        "tsconfig.node.json",
    ):
        plan = _plan([f"ui/{name}", "ui/src/a.ts"])
        assert plan.mode == "all", name
        assert name in plan.reason


def test_a_lockfile_above_the_folder_counts_too() -> None:
    assert _plan(["pnpm-lock.yaml"]).mode == "all"
    assert _plan(["package.json"]).mode == "all"


def test_a_config_name_in_an_unrelated_folder_does_not() -> None:
    assert _plan(["services/api/package.json", "ui/src/a.ts"]).mode == "related"


def test_a_pinned_tool_version_change_runs_every_test() -> None:
    for path in ("mise.toml", "mise.lock", ".config/mise.toml", ".node-version", "ui/.nvmrc"):
        assert _plan([path]).mode == "all", path


def test_a_setup_file_runs_every_test() -> None:
    assert _plan(["ui/src/test-setup.ts"]).mode == "all"
    assert _plan(["ui/tests/setup/env.ts"]).mode == "all"


def test_a_non_source_file_in_the_folder_runs_every_test() -> None:
    plan = _plan(["ui/tests/fixtures/entries.json"])
    assert plan.mode == "all"
    assert "entries.json" in plan.reason


def test_notes_in_the_folder_run_nothing() -> None:
    assert _plan(["ui/README.md", "ui/ARCHITECTURE.md"]).mode == "none"


def test_a_deleted_or_moved_source_file_runs_every_test() -> None:
    plan = _plan(["ui/src/old.ts", "ui/src/new.ts"], existing=["ui/src/new.ts"])
    assert plan.mode == "all"
    assert "old.ts" in plan.reason


def test_a_source_file_outside_the_folder_is_still_asked_about() -> None:
    plan = _plan(["docs/design/qa/a.ts", "ui/src/a.ts"])
    assert plan.mode == "related"
    assert plan.files == ("docs/design/qa/a.ts", "ui/src/a.ts")


def test_files_that_are_no_node_source_outside_the_folder_are_ignored() -> None:
    plan = _plan(["src/app/main.py", "docs/x.md", "ui/src/a.ts"])
    assert plan.mode == "related"
    assert plan.files == ("ui/src/a.ts",)


def test_a_change_the_node_tests_cannot_read_runs_nothing() -> None:
    assert _plan(["src/app/main.py", "docs/x.md"]).mode == "none"


def test_a_folder_at_the_root_reads_every_path_as_its_own() -> None:
    assert node_test.plan(["src/a.ts", "package.json"], ".", exists=lambda _: True).mode == "all"
    assert node_test.plan(["src/a.ts"], ".", exists=lambda _: True).files == ("src/a.ts",)


def test_every_test_measures_coverage_only_where_the_folder_has_a_floor() -> None:
    every = node_test.Plan("all", (), "base unknown")
    assert node_test.command(every, coverage=True, root=_ROOT) == ["pnpm", "exec", "vitest", "run", "--coverage"]
    assert node_test.command(every, coverage=False, root=_ROOT) == ["pnpm", "exec", "vitest", "run"]


def test_related_tests_never_measure_coverage() -> None:
    plan = node_test.Plan("related", ("ui/src/a.ts",), "")
    cmd = node_test.command(plan, coverage=True, root=_ROOT)
    assert cmd[:5] == ["pnpm", "exec", "vitest", "related", "--run"]
    assert "--passWithNoTests" in cmd
    assert "--coverage" not in cmd
    assert cmd[-1] == str(_ROOT / "ui/src/a.ts")


def test_run_executes_the_command_the_plan_names_in_the_folder(tmp_path: Path) -> None:
    calls: list[tuple[list[str], Path]] = []

    def execute(cmd: list[str], cwd: Path) -> int:
        calls.append((cmd, cwd))
        return 0

    code = node_test.run(tmp_path, "ui", coverage=True, whole=True, changed=None, execute=execute)
    assert code == 0
    assert calls == [(["pnpm", "exec", "vitest", "run", "--coverage", "--passWithNoTests"], tmp_path / "ui")]


def test_the_release_run_is_every_test_whatever_changed(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    node_test.run(tmp_path, "ui", coverage=True, whole=True, changed=["ui/src/a.ts"], execute=lambda c, _: calls.append(c) or 0)
    assert calls == [["pnpm", "exec", "vitest", "run", "--coverage", "--passWithNoTests"]]


def test_a_plan_of_nothing_runs_no_vitest(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    code = node_test.run(tmp_path, "ui", coverage=True, whole=False, changed=["ui/README.md"], execute=lambda c, _: calls.append(c) or 0)
    assert code == 0
    assert calls == []


@pytest.mark.parametrize(
    ("folder", "changed"),
    [
        ("frontend", ["backend/src/render.py"]),
        ("frontend", ["backend/fixtures/parity.json"]),
        ("frontend", ["frontend/fixtures/parity.json"]),
        ("frontend", ["design/spec.md"]),
        ("frontend", ["backend/src/deleted.py", "frontend/src/a.ts"]),
        (".", ["backend/src/render.py"]),
    ],
)
def test_declared_data_inputs_run_every_node_test(tmp_path: Path, folder: str, changed: list[str]) -> None:
    config = tmp_path / ".config"
    (config / "blueprint").mkdir(parents=True)
    step = "ui-test" if folder == "." else "frontend::test"
    (config / "blueprint/step-inputs.toml").write_text(f'"{step}" = ["{folder}/*"]\n')
    (config / "gate-inputs.toml").write_text(f'"{step}" = ["backend/*", "design/spec.md"]\n')
    for path in changed:
        if path.endswith(".ts"):
            source = tmp_path / path
            source.parent.mkdir(parents=True, exist_ok=True)
            source.touch()
    calls: list[list[str]] = []
    code = node_test.run(tmp_path, folder, coverage=True, whole=False, changed=changed, execute=lambda c, _: calls.append(c) or 7)
    assert code == 7
    assert calls == [["pnpm", "exec", "vitest", "run", "--coverage", "--passWithNoTests"]]


@pytest.mark.parametrize("changed", [["docs/README.md"], ["backend/unrelated.py"], ["frontend/README.md"]])
def test_undeclared_notes_and_narrowed_inputs_skip_node_tests(tmp_path: Path, changed: list[str]) -> None:
    config = tmp_path / ".config"
    (config / "blueprint").mkdir(parents=True)
    (config / "blueprint/step-inputs.toml").write_text('"frontend::test" = ["backend/*", "frontend/*"]\n')
    (config / "gate-inputs.toml").write_text(
        '"frontend::test" = ["frontend/src/*"]\n[narrow]\n"frontend::test" = "tests read only frontend source"\n'
    )
    calls: list[list[str]] = []
    assert node_test.run(tmp_path, "frontend", coverage=True, whole=False, changed=changed, execute=lambda c, _: calls.append(c) or 0) == 0
    assert calls == []


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_the_node_test_base_covers_work_already_pushed_to_the_branch_remote(tmp_path: Path) -> None:
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    _git(work, "commit", "-q", "--allow-empty", "-m", "base")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "-u", "origin", "main")
    fork = _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "-b", "feature")
    _git(work, "commit", "-q", "--allow-empty", "-m", "mine")
    assert protected.widest_base_of(work) == fork
    _git(work, "push", "-q", "-u", "origin", "feature")
    assert protected.widest_base_of(work) == fork
