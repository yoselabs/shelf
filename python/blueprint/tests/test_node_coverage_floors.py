from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.part_checks import report
from blueprint.stacks.node import coverage_floor_lock, coverage_floors
from blueprint.stacks.node.testing import node_workspace
from blueprint.testing import run_exception_cli
from python.blueprint.tests.apply_plan_support import fake_the_cli_tools

from blueprint import __main__, findings, floor_adoption, init, node_test, ratchet, render, shelf_sources, status

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.testing import Repo


def _vitest(figure: float) -> Callable[[list[str], Path], int]:
    def execute(argv: list[str], cwd: Path) -> int:
        for argument in argv:
            if argument.startswith("--outputFile.json="):
                Path(argument.partition("=")[2]).write_text('{"numPassedTests":1,"numFailedTests":0}', encoding="utf-8")
        for argument in argv:
            if argument.startswith("--coverage.reportsDirectory="):
                folder = Path(argument.partition("=")[2])
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "coverage-summary.json").write_text(
                    json.dumps({"total": {metric: {"pct": figure} for metric in ("lines", "branches", "functions", "statements")}})
                )
        thresholds = [float(argument.partition("=")[2]) for argument in argv if argument.startswith("--coverage.thresholds.")]
        return int(any(figure < threshold for threshold in thresholds))

    return execute


def test_node_test_entrypoint_starts_in_a_fresh_process() -> None:
    result = subprocess.run([sys.executable, "-I", "-m", "blueprint.node_test", "--help"], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_an_unrecorded_part_owes_every_resolved_minimum(repo: Repo) -> None:
    node_workspace(repo)
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(90)) == 1


def install_vitest(repo: Repo, monkeypatch: pytest.MonkeyPatch, failing: str = "") -> None:
    tool = repo.bin_dir / "pnpm"
    tool.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "if 'biome' in sys.argv: print('{\"diagnostics\":[]}'); sys.exit(0)\n"
        "if 'vitest' not in sys.argv: sys.exit(0)\n"
        f"if pathlib.Path.cwd().name == {failing!r}: sys.exit(1)\n"
        "for argument in sys.argv[1:]:\n"
        "    if argument.startswith('--outputFile.json='):\n"
        "        counts = {'numPassedTests':1,'numFailedTests':0}\n"
        "        pathlib.Path(argument.partition('=')[2]).write_text(json.dumps(counts),encoding='utf-8')\n"
        "    if argument.startswith('--coverage.reportsDirectory='):\n"
        "        folder = pathlib.Path(argument.partition('=')[2])\n"
        "        folder.mkdir(parents=True, exist_ok=True)\n"
        "        total = {metric:{'pct':50} for metric in ('lines','branches','functions','statements')}\n"
        "        (folder/'coverage-summary.json').write_text(json.dumps({'total':total}),encoding='utf-8')\n",
        encoding="utf-8",
    )
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", repo.env["PATH"])


def test_existing_ratchet_command_locks_coverage(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    node_workspace(repo)
    install_vitest(repo, monkeypatch)
    assert __main__.main(["gate", "ratchet", "--repo", str(repo.root), "--lock"]) == 0
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 50}


def test_locked_floor_holds_and_can_only_rise(repo: Repo) -> None:
    node_workspace(repo)
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(50)) == 0
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(49)) == 1
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(60)) == 0
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 60}
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(100)) == 0
    loaded = ratchet.load(repo.root)
    assert isinstance(loaded, dict)
    assert coverage_floors.ROW not in loaded
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(49)) == 1


@pytest.mark.parametrize("alteration", ["lowered", "invented"])
def test_hand_written_or_lowered_floors_are_refused(repo: Repo, alteration: str) -> None:
    node_workspace(repo)
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    path = repo.root / ratchet.RECORD
    data = json.loads(path.read_text(encoding="utf-8"))
    values = data[coverage_floors.ROW]
    values["backend::lines" if alteration == "lowered" else "invented::lines"] = 6000
    path.write_text(json.dumps(data), encoding="utf-8")
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(100)) == 1
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 1


def test_a_floor_cannot_be_lowered_against_the_base_even_with_a_generated_receipt(repo: Repo) -> None:
    node_workspace(repo)
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    base = (repo.root / ratchet.RECORD).read_text(encoding="utf-8")
    repo.commit()
    repo.git("checkout", "-qb", "coverage")
    data = json.loads(base)
    data[coverage_floors.ROW]["backend::lines"] += 100
    repo.write(ratchet.RECORD, json.dumps(data))
    coverage_floors.receipt(repo.root)
    assert "base allows" in coverage_floors.problem(repo.root)


def test_improved_coverage_is_advisory_until_locked(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    node_workspace(repo)
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(60)) == 0
    assert "floor can rise" in capsys.readouterr().out
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 50}


def test_generated_floor_proof_survives_a_cold_checkout(repo: Repo) -> None:
    node_workspace(repo)
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    shutil.rmtree(repo.root / ".cache")
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(50)) == 0


def test_partial_runs_do_not_judge_coverage_or_its_record(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(ratchet.RECORD, json.dumps({coverage_floors.ROW: {"backend::lines": 9900}}))
    assert node_test.run(repo.root, "backend", coverage=True, whole=False, changed=["backend/src/value.ts"], execute=_vitest(0)) == 0


@pytest.mark.parametrize(("workspace", "child", "expected"), [(90, 50, (1, 0)), (100, 49, (0, 1))])
def test_workspace_minimum_and_part_floor_are_independent(repo: Repo, workspace: float, child: float, expected: tuple[int, int]) -> None:
    node_workspace(repo)
    repo.write("vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:95,branches:95}}}};")
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0

    def workspace_vitest(argv: list[str], cwd: Path) -> int:
        assert argv[argv.index("--config") + 1] == str(repo.root / "vitest.config.ts")
        assert "--passWithNoTests=false" in argv
        return _vitest(workspace)(argv, cwd)

    assert (
        node_test.run(repo.root, ".", coverage=True, whole=True, changed=None, execute=workspace_vitest),
        node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(child)),
    ) == expected


def test_workspace_run_ignores_test_files_outside_its_root(repo: Repo) -> None:
    node_workspace(repo)
    nested = repo.root / "web"
    nested.mkdir()
    for name in ("package.json", "pnpm-workspace.yaml", ".config", "backend", "frontend"):
        shutil.move(repo.root / name, nested / name)
    repo.write("web/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:95}}}};")
    repo.write("scripts/extra.test.js", "export const test = 1;\n")
    assert node_test.run(repo.root, "web", coverage=True, whole=True, changed=None, execute=_vitest(100)) == 0


def test_inline_workspace_config_retains_its_authored_coverage_scope(repo: Repo) -> None:
    node_workspace(repo)
    path = repo.root / "package.json"
    package = json.loads(path.read_text(encoding="utf-8"))
    package["vitest"] = {
        "test": {"include": ["backend/**/*.test.ts"], "coverage": {"include": ["backend/src/value.ts"], "thresholds": {"lines": 95}}}
    }
    repo.write("package.json", json.dumps(package))

    def execute(argv: list[str], cwd: Path) -> int:
        config = Path(argv[argv.index("--config") + 1])
        code = f"import config from {json.dumps(config.as_uri())}; process.stdout.write(JSON.stringify(await config({{}})));"
        done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=cwd, capture_output=True, text=True, check=True)
        test = json.loads(done.stdout)["test"]
        assert test["include"] == ["backend/**/*.test.ts"]
        assert test["coverage"]["include"] == ["backend/src/value.ts"]
        assert not test.get("exclude")
        return _vitest(100)(argv, cwd)

    assert node_test.run(repo.root, ".", coverage=True, whole=True, changed=None, execute=execute) == 0


def test_obligation_displays_the_floor_and_minimum(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write(".config/blueprint.toml", "[gate]\nrelease-gate = true\n")
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    render.write(repo.root)
    row = next(row for row in report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum")
    assert row.state == "in place", row.evidence
    assert "floor lines=50 (minimum 91)" in row.evidence


def test_adoption_locks_coverage_without_new_lint_steps(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    node_workspace(repo)
    install_vitest(repo, monkeypatch)
    assert floor_adoption.remove_unused(repo.root, date(2027, 1, 2), repo.env) == ""
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 50}
    assert coverage_floors.problem(repo.root) == ""
    assert (repo.root / ".config/coverage-floor.json").is_file()
    (repo.bin_dir / "pnpm").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    assert floor_adoption.remove_unused(repo.root, date(2027, 1, 2), repo.env) == ""
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 50}


def test_failed_coverage_adoption_reports_the_error_without_writing_floors(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    node_workspace(repo)
    install_vitest(repo, monkeypatch)
    (repo.bin_dir / "pnpm").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    error = floor_adoption.remove_unused(repo.root, date(2027, 1, 2), repo.env)
    assert error == ""
    assert "full coverage run failed; no floors written" in capsys.readouterr().err
    assert not (repo.root / ".config/coverage-floor.json").exists()
    assert coverage_floors.recorded(repo.root) == {}


def test_apply_keeps_upgrades_and_measurable_floors_when_another_parts_tests_fail(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    node_workspace(repo)
    fake_the_cli_tools(repo, monkeypatch)
    install_vitest(repo, monkeypatch, "backend")
    snapshot = shelf_sources.snapshot_tag()
    repo.write(
        "pyproject.toml",
        '[project]\nname="app"\nversion="0"\nrequires-python=">=3.12"\n'
        '[tool.uv.sources]\nany-agent={git="https://github.com/yoselabs/shelf",subdirectory="python/any-agent",tag="blueprint-v1"}\n',
    )
    repo.write("uv.lock", "version = 1\n")
    repo.write("pnpm-lock.yaml", "")
    repo.write(findings.RECORD, "{}")
    repo.commit()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    digest = status.build(repo.root, repo.env, planned.run, planned.fixable).digest
    assert status.apply(repo.root, repo.env, digest) == 1
    said = capsys.readouterr()
    assert "rows left" in said.out.splitlines()[-1], said.out + said.err
    assert "every file is back" not in said.err
    assert f'tag="{snapshot}"' in (repo.root / "pyproject.toml").read_text().replace(" ", "")
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 91}
    assert not any(key.startswith("backend::") for key in coverage_floors.recorded(repo.root))
    assert coverage_floors.thresholds(repo.root, "frontend", {"lines": 92}) == {"lines": 50}
    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=_vitest(50)) == 1
    assert node_test.run(repo.root, "frontend", coverage=True, whole=True, changed=None, execute=_vitest(50)) == 0
    assert "backend: full coverage run failed; no floors written" in said.err
    row = next(row for row in report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum")
    assert row.state == "missing"
    assert "full coverage run failed" in row.evidence
    assert coverage_floors.ROW in next(line for line in said.out.splitlines() if line.startswith("apply: failing rows after verification:"))


def test_manual_lock_still_refuses_a_failed_measurement(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")

    def execute(argv: list[str], cwd: Path) -> int:
        return 1 if cwd.name == "backend" else _vitest(50)(argv, cwd)

    assert coverage_floor_lock.lock(repo.root, execute=execute) == 1
    assert "backend: full coverage run failed" in capsys.readouterr().err
    assert coverage_floors.thresholds(repo.root, "frontend", {"lines": 92}) == {"lines": 50}
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    render.write(repo.root)
    row = next(row for row in report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum")
    assert row.state == "in place", row.evidence


@pytest.mark.parametrize("origin", ["local", "workspace"])
@pytest.mark.parametrize("include", [True, False])
def test_part_full_run_preserves_authored_scope_and_supplies_only_missing_include(repo: Repo, origin: str, *, include: bool) -> None:
    node_workspace(repo)
    coverage = {"exclude": ["**/ignored.ts"], "thresholds": {"lines": 100}}
    if include:
        coverage["include"] = ["backend/src/value.ts" if origin == "workspace" else "src/value.ts"]
    path = "backend/vitest.config.ts" if origin == "local" else "vitest.config.ts"
    if origin == "workspace":
        (repo.root / "backend/vitest.config.ts").unlink()
    repo.write(path, "export default " + json.dumps({"test": {"coverage": coverage}}) + ";")
    repo.write("backend/src/ignored.ts", "export const ignored = 1;")

    def execute(argv: list[str], cwd: Path) -> int:
        config = Path(argv[argv.index("--config") + 1])
        code = f"import config from {json.dumps(config.as_uri())}; process.stdout.write(JSON.stringify(await config({{}})));"
        done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=cwd, capture_output=True, text=True, check=True)
        actual = json.loads(done.stdout)["test"]["coverage"]
        assert "**/ignored.ts" in actual["exclude"]
        assert actual["thresholds"] == coverage["thresholds"]
        expected = coverage["include"] if include else ["backend/src/ignored.ts", "backend/src/value.ts"]
        if not include and origin == "local":
            expected = ["src/ignored.ts", "src/value.ts"]
        assert actual["include"] == expected
        return _vitest(100)(argv, cwd)

    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=execute) == 0


@pytest.mark.parametrize("config", ["local", "workspace"])
def test_browser_only_part_does_not_execute_other_parts_tests(repo: Repo, config: str, capsys: pytest.CaptureFixture[str]) -> None:
    node_workspace(repo)
    (repo.root / "frontend/e2e/src/value.test.ts").unlink()
    repo.write("frontend/e2e/browser.spec.ts", 'import {test} from "@playwright/test"; test("browser", async () => {});')
    if config == "workspace":
        repo.write("vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:90}}}};")
        (repo.root / "frontend/e2e/vitest.config.ts").unlink()
    repo.write("pnpm-lock.yaml", "")
    render.write(repo.root)
    rows = [row for row in report(repo.root) if row.part.folder == "frontend/e2e" and row.job in {"tests", "coverage minimum"}]
    assert len(rows) == 2
    assert all(row.state == "missing" and "no test files in this part" in row.evidence for row in rows)
    calls: list[list[str]] = []
    assert (
        node_test.run(repo.root, "frontend/e2e", coverage=True, whole=True, changed=None, execute=lambda argv, cwd: calls.append(argv) or 0)
        == 1
    )
    assert not calls
    assert "no test files in this part" in capsys.readouterr().err


@pytest.mark.parametrize("loss", ["tests", "coverage"])
def test_lock_cannot_erase_a_parts_floor_when_it_cannot_be_judged(repo: Repo, loss: str) -> None:
    node_workspace(repo)
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    held = {key: value for key, value in coverage_floors.recorded(repo.root).items() if key.startswith("backend::")}
    if loss == "tests":
        (repo.root / "backend/src/value.test.ts").unlink()
    else:
        repo.write("backend/vitest.config.ts", "export default {test:{}};")
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(100)) == 1
    assert coverage_floors.recorded(repo.root) == held


@pytest.mark.parametrize("overridden", [False, True])
@pytest.mark.parametrize("recorded", [False, True])
def test_lock_judges_each_part_independently(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, overridden: bool, recorded: bool
) -> None:
    node_workspace(repo)
    install_vitest(repo, monkeypatch)
    if recorded:
        assert coverage_floor_lock.lock(repo.root, execute=_vitest(40)) == 0
    held = {key: value for key, value in coverage_floors.recorded(repo.root).items() if key.startswith("frontend/e2e::")}
    (repo.root / "frontend/e2e/src/value.test.ts").unlink()
    if overridden:
        for job in ("tests", "coverage-minimum"):
            added = run_exception_cli(
                repo.root,
                [
                    "add",
                    "override",
                    f"stack.node.obligation.{job}",
                    "--project",
                    "frontend/e2e",
                    "--expires",
                    "2027-01-03",
                    "--reason",
                    "browser tests",
                ],
                date(2027, 1, 2),
            )
            assert added.returncode == 0, added.stderr
            confirmed = run_exception_cli(
                repo.root, ["yes", added.stdout.split(":", 1)[0], "--said", "Yes, browser tests cover this part"], date(2027, 1, 2)
            )
            assert confirmed.returncode == 0, confirmed.stderr
    capsys.readouterr()
    assert __main__.main(["gate", "ratchet", "--repo", str(repo.root), "--lock"]) == (0 if overridden else 1)
    errors = capsys.readouterr().err.splitlines()
    assert errors == [] if overridden else len(errors) == 1 and "frontend/e2e" in errors[0] and "no test files" in errors[0]
    floors = coverage_floors.recorded(repo.root)
    assert {key: value for key, value in floors.items() if key.startswith("frontend/e2e::")} == held
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 50}
    assert coverage_floors.thresholds(repo.root, "frontend", {"lines": 92}) == {"lines": 50}


def test_apply_remeasures_coverage_after_config_changes(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    def apply() -> None:
        planned = status.judged(repo.root, repo.env, audit=False, concern=None)
        digest = status.build(repo.root, repo.env, planned.run, planned.fixable).digest
        assert status.apply(repo.root, repo.env, digest) in {0, 1}

    node_workspace(repo)
    fake_the_cli_tools(repo, monkeypatch)
    install_vitest(repo, monkeypatch)
    repo.write("pnpm-lock.yaml", "")
    config = (repo.root / "backend/vitest.config.ts").read_text()
    repo.write("backend/vitest.config.ts", "export default {test:{coverage:{}}};")
    apply()
    repo.write(".config/checks/uv.lock", "version = 1\n")
    render.write(repo.root)
    row = next(row for row in report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum")
    assert "no enabled coverage thresholds object" in row.evidence
    assert floor_adoption.COVERAGE_LABEL not in init.plan_steps(repo.root, ("node",), repo.env, hooks=False, beads=False)
    repo.write("backend/vitest.config.ts", config)
    render.write(repo.root)
    row = next(row for row in report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum")
    assert "no enabled coverage thresholds object" not in row.evidence
    steps = init.plan_steps(repo.root, ("node",), repo.env, hooks=False, beads=False)
    assert floor_adoption.COVERAGE_LABEL in steps
    apply()
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 50}


@pytest.mark.parametrize("change", ["source", "fresh-clone"])
def test_adopted_coverage_does_not_rerun_on_apply(repo: Repo, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    node_workspace(repo)
    fake_the_cli_tools(repo, monkeypatch)
    install_vitest(repo, monkeypatch)
    repo.write("pnpm-lock.yaml", "")
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    if change == "source":
        repo.write("backend/src/value.ts", "export const value = 2;\n")
    else:
        repo.commit()
        shutil.rmtree(repo.root / ".cache")
    marker = repo.root / "coverage-executed"
    tool = repo.bin_dir / "pnpm"
    script = tool.read_text()
    tool.write_text(
        script.replace(
            "if 'vitest' not in sys.argv:", f"if 'vitest' in sys.argv: pathlib.Path({str(marker)!r}).touch()\nif 'vitest' not in sys.argv:"
        )
    )
    steps = init.plan_steps(repo.root, ("node",), repo.env, hooks=False, beads=False)
    assert floor_adoption.COVERAGE_LABEL not in steps
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    digest = status.build(repo.root, repo.env, planned.run, planned.fixable).digest
    assert status.apply(repo.root, repo.env, digest) in {0, 1}
    assert floor_adoption.freeze_coverage(repo.root) == ""
    assert not marker.exists()


def test_a_parts_project_config_cannot_launch_another_parts_tests(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(
        "backend/vitest.config.ts",
        'export default {test:{projects:["../frontend"],coverage:{thresholds:{lines:90}}}};',
    )

    def execute(argv: list[str], cwd: Path) -> int:
        config = Path(argv[argv.index("--config") + 1])
        code = f"import config from {json.dumps(config.as_uri())}; await config({{}});"
        done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=cwd, capture_output=True, text=True, check=False)
        assert done.returncode != 0
        assert "cannot prove test ownership" in done.stderr
        return done.returncode

    assert node_test.run(repo.root, "backend", coverage=True, whole=True, changed=None, execute=execute) != 0


def test_embedded_script_part_owes_no_coverage_and_does_not_block_package_lock(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.declare_module("scripts")
    repo.write("scripts/app.js", "export const value = 1;")
    repo.write("scripts/vitest.config.ts", "export default {test:{coverage:{}}};")
    repo.write("app/package.json", '{"name":"app","devDependencies":{"vitest":"5.1.2"}}')
    repo.write("app/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:90}}}};")
    repo.write("app/src/value.ts", "export const value = 1;")
    repo.write("app/src/value.test.ts", 'import {test} from "vitest"; test("owned", () => {});')
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    assert coverage_floors.recorded(repo.root) == {"app::lines": 5000}
    assert "scripts" not in capsys.readouterr().err
    assert not any(row.job == "coverage minimum" and row.part.folder == "scripts" for row in report(repo.root))


def test_first_floor_for_an_unrecorded_part_does_not_lower_an_existing_floor(repo: Repo) -> None:
    node_workspace(repo)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(100)) == 0
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(100)) == 0
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(50)) == 0


@pytest.mark.parametrize(("base_figure", "today", "expected"), [(None, 40, 0), (50, 40, 1), (50, 60, 0)])
def test_coverage_lock_compares_with_merge_base(repo: Repo, base_figure: int | None, today: int, expected: int) -> None:
    node_workspace(repo)
    if base_figure is not None:
        assert coverage_floor_lock.lock(repo.root, execute=_vitest(base_figure)) == 0
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(70)) == 0
    assert coverage_floor_lock.lock(repo.root, execute=_vitest(today)) == expected
    assert coverage_floors.thresholds(repo.root, "backend", {"lines": 91}) == {"lines": 70 if expected else today}
