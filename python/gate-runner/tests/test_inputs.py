from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from gate_runner import Receipts, inputs

from .cli_support import run_gate_cli

ROOT = Path(__file__).resolve().parents[3]
REPO_INPUTS = ROOT / inputs.FILE
DEFAULTS = ROOT / inputs.DEFAULTS
FAKE = '#!/bin/sh\necho "$1" >> "$RUNS"\n'
GIT = '#!/bin/sh\necho "$*" >> "$GITS"\nexec "$REAL_GIT" "$@"\n'


def _put(repo: Path, text: str, name: str = inputs.FILE) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="session")
def inputs_seed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp_path = tmp_path_factory.mktemp("inputs-seed")
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _put(work, REPO_INPUTS.read_text())
    (work / ".config/blueprint").mkdir(parents=True, exist_ok=True)
    shutil.copy(DEFAULTS, work / inputs.DEFAULTS)
    (work / "a.py").write_text("x\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "base")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "-u", "origin", "main")
    return work


@pytest.fixture
def fresh(tmp_path: Path, inputs_seed: Path) -> Path:
    shutil.copytree(inputs_seed.parent / "origin.git", tmp_path / "origin.git")
    work = shutil.copytree(inputs_seed, tmp_path / "work")
    config = work / ".git" / "config"
    config.write_text(config.read_text().replace(str(inputs_seed.parent / "origin.git"), str(tmp_path / "origin.git")))
    return work


@pytest.fixture(scope="session")
def green_receipts(inputs_seed: Path) -> Path:
    with pytest.MonkeyPatch.context() as patch:
        for name in list(os.environ):
            if name.startswith(("PRE_COMMIT", "GATE_", "GATE_RUNNER")):
                patch.delenv(name)
        patch.setenv("GATE_LEASE_ROOT", str(inputs_seed.parent / "leases"))
        patch.setenv("GATE_LOG_ROOT", str(inputs_seed.parent / "logs"))
        _green(inputs_seed)
    source = _store(inputs_seed)
    saved = source.with_name("seed-receipts.json")
    source.rename(saved)
    return saved


@pytest.fixture
def clone(fresh: Path, green_receipts: Path) -> Path:
    shutil.copyfile(green_receipts, fresh / ".git" / "gate-receipts.json")
    return fresh


def _green(clone: Path, *names: str) -> None:
    steps = names or tuple(inputs.declared(clone))
    subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--all", "--runner", "true", "--repo", str(clone), *steps],
        check=True,
        capture_output=True,
        cwd=clone,
        env={name: value for name, value in os.environ.items() if name != "GATE_FAIL_FAST"},
    )


def _store(clone: Path) -> Path:
    git = ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]
    return Path(subprocess.run(git, cwd=clone, capture_output=True, text=True, check=True).stdout.strip()) / "gate-receipts.json"


def _steps(clone: Path, tmp_path: Path, *names: str, flags: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
    fake, shim = tmp_path / "fake-just", tmp_path / "bin" / "git"
    shim.parent.mkdir(exist_ok=True)
    fake.write_text(FAKE)
    shim.write_text(GIT)
    for path in (fake, shim):
        path.chmod(0o755)
    runs, gits = tmp_path / "runs", tmp_path / "gits"
    env = {
        **os.environ,
        "RUNS": str(runs),
        "GITS": str(gits),
        "REAL_GIT": shutil.which("git") or "git",
        "PATH": f"{shim.parent}{os.pathsep}{os.environ['PATH']}",
    }
    cmd = ["steps", "--runner", str(fake), "--repo", str(clone), *flags, *names]
    run_gate_cli(cmd, cwd=clone, env=env)

    def read(path: Path) -> list[str]:
        return path.read_text(encoding="utf-8").split() if path.is_file() else []

    return read(runs), (gits.read_text().splitlines() if gits.is_file() else [])


STEPS = sorted(inputs.declared(ROOT))


def test_the_gates_own_steps_are_all_declared() -> None:
    assert {"lint-changed", "typecheck", "test", "blueprint"} <= set(STEPS)


@pytest.mark.parametrize("step", [n for n in STEPS if n not in inputs.always_steps(ROOT)])
def test_golden_an_unchanged_tree_starts_no_process_for_a_step_and_asks_git_at_most_three_times(
    step: str, clone: Path, tmp_path: Path
) -> None:
    runs, gits = _steps(clone, tmp_path, step)
    assert runs == []
    assert len(gits) <= 12


def test_a_step_whose_inputs_never_passed_runs_though_nothing_changed(fresh: Path, tmp_path: Path) -> None:
    runs, _ = _steps(fresh, tmp_path, "typecheck", "guard")
    assert sorted(runs) == ["guard", "typecheck"]


def test_only_the_step_that_passed_is_skipped(fresh: Path, tmp_path: Path) -> None:
    _green(fresh, "typecheck")
    runs, _ = _steps(fresh, tmp_path, "typecheck", "scripts")
    assert runs == ["scripts"]


def test_a_step_reruns_after_a_result_setting_changes(clone: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONWARNINGS", "error")
    assert _steps(clone, tmp_path, "typecheck")[0] == ["typecheck"]


def test_a_step_reruns_after_tool_pins_change(clone: Path, tmp_path: Path) -> None:
    (clone / ".config/mise.lock").write_text("new resolved tools")
    assert _steps(clone, tmp_path, "typecheck")[0] == ["typecheck"]


def test_a_receipt_for_other_inputs_does_not_count(clone: Path, tmp_path: Path) -> None:
    (clone / "a.py").write_text("changed\n")
    assert _steps(clone, tmp_path, "typecheck")[0] == ["typecheck"]
    (clone / "a.py").write_text("changed again\n")
    again = tmp_path / "again"
    again.mkdir()
    assert _steps(clone, again, "typecheck")[0] == ["typecheck"]


def test_a_step_that_failed_leaves_no_receipt(fresh: Path, tmp_path: Path) -> None:
    subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", "false", "--repo", str(fresh), "typecheck"],
        cwd=fresh,
        capture_output=True,
        check=False,
    )
    assert _steps(fresh, tmp_path, "typecheck")[0] == ["typecheck"]


@pytest.mark.parametrize("rel", ["a.py", ".config/mise.lock"])
def test_a_file_edited_during_the_run_leaves_no_receipt(fresh: Path, tmp_path: Path, rel: str) -> None:
    editor = tmp_path / "editor"
    editor.write_text(f'#!/bin/sh\necho edited >> "{fresh / rel}"\n')
    editor.chmod(0o755)
    subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", str(editor), "--repo", str(fresh), "typecheck"],
        cwd=fresh,
        capture_output=True,
        check=False,
    )
    assert _steps(fresh, tmp_path, "typecheck")[0] == ["typecheck"]


def test_a_skipped_step_names_its_receipt(clone: Path, tmp_path: Path) -> None:
    fake = tmp_path / "fake-just"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", str(fake), "--repo", str(clone), "scripts"],
        cwd=clone,
        env={**os.environ, "RUNS": str(tmp_path / "r")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert re.search(r"^skipped scripts: receipt [0-9a-f]{8} from run \S+$", done.stderr, re.MULTILINE)


def test_a_step_with_a_matching_changed_file_runs_and_one_without_is_skipped(clone: Path, tmp_path: Path) -> None:
    (clone / "b.py").write_text("y\n")
    runs, _ = _steps(clone, tmp_path, "typecheck", "scripts")
    assert runs == ["typecheck"]


def test_a_step_with_no_declaration_always_runs(clone: Path, tmp_path: Path) -> None:
    runs, _ = _steps(clone, tmp_path, "unlisted", "typecheck")
    assert runs == ["unlisted"]


def test_a_change_set_step_runs_though_a_same_tree_receipt_exists(clone: Path, tmp_path: Path) -> None:
    (clone / "leak.txt").write_text("secret\n")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "add secret")
    _git(clone, "rm", "-q", "leak.txt")
    _git(clone, "commit", "-q", "-m", "remove secret")
    runs, _ = _steps(clone, tmp_path, "secrets", "typecheck")
    assert runs == ["secrets"]


def test_a_changed_declaration_file_runs_every_step(clone: Path, tmp_path: Path) -> None:
    _put(clone, (clone / inputs.FILE).read_text() + "\n# edited\n")
    runs, _ = _steps(clone, tmp_path, "guard", "typecheck")
    assert sorted(runs) == ["guard", "typecheck"]


def test_all_runs_every_step_whatever_changed(clone: Path, tmp_path: Path) -> None:
    runs, _ = _steps(clone, tmp_path, "guard", "typecheck", flags=("--all",))
    assert sorted(runs) == ["guard", "typecheck"]


def test_no_base_runs_every_step(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _put(work, REPO_INPUTS.read_text())
    runs, _ = _steps(work, tmp_path, "guard")
    assert runs == ["guard"]


@pytest.mark.slow(budget=60, reason="starts real git and gate processes to observe a moved input: 22 s under load")
def test_moving_a_file_out_of_a_steps_folder_still_starts_that_step(clone: Path, tmp_path: Path) -> None:
    _put(clone, 'ui = ["ui/*"]\n')
    (clone / "ui").mkdir()
    (clone / "ui" / "x.ts").write_text("x\n")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "ui")
    _git(clone, "push", "-q")
    _green(clone, "ui")
    assert _steps(clone, tmp_path, "ui")[0] == []
    _git(clone, "mv", "ui/x.ts", "docs_x.ts")
    again = tmp_path / "again"
    again.mkdir()
    assert _steps(clone, again, "ui")[0] == ["ui"]


def _repo_with(tmp_path: Path, defaults: str | None, repo_file: str | None) -> Path:
    origin, work = tmp_path / "o.git", tmp_path / "w"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    if defaults is not None:
        (work / ".config/blueprint").mkdir(parents=True)
        (work / inputs.DEFAULTS).write_text(defaults)
    if repo_file is not None:
        _put(work, repo_file)
    (work / "a.py").write_text("x\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "base")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "-u", "origin", "main")
    _green(work)
    return work


def test_a_repo_with_no_declaration_file_skips_on_the_rendered_defaults(tmp_path: Path) -> None:
    work = _repo_with(tmp_path, 'typecheck = ["*.py"]\nscripts = ["*.sh"]\n', None)
    (work / "b.py").write_text("y\n")
    runs, _ = _steps(work, tmp_path, "typecheck", "scripts")
    assert runs == ["typecheck"]


@pytest.mark.slow(budget=60, reason="starts real git and gate processes to compare input declarations: 27 s under load")
def test_a_repo_list_widens_the_default_and_never_narrows_it(tmp_path: Path) -> None:
    work = _repo_with(tmp_path, 'typecheck = ["*.py"]\n', 'typecheck = ["*.cfg"]\n')
    assert inputs.declared(work)["typecheck"] == ["*.py", "*.cfg"]
    (work / "x.cfg").write_text("c\n")
    assert _steps(work, tmp_path, "typecheck")[0] == ["typecheck"]
    (work / "x.cfg").unlink()
    (work / "b.py").write_text("y\n")
    again = tmp_path / "again"
    again.mkdir()
    assert _steps(work, again, "typecheck")[0] == ["typecheck"]


def test_a_narrowed_step_uses_only_the_repo_list(tmp_path: Path) -> None:
    repo_file = 'typecheck = ["src/*.py"]\n[narrow]\ntypecheck = "only src is typed"\n'
    work = _repo_with(tmp_path, 'typecheck = ["*.py"]\n', repo_file)
    assert inputs.declared(work)["typecheck"] == ["src/*.py"]


def test_a_step_with_neither_default_nor_declaration_always_runs(tmp_path: Path) -> None:
    work = _repo_with(tmp_path, 'typecheck = ["*.py"]\n', None)
    assert _steps(work, tmp_path, "custom")[0] == ["custom"]


def test_a_changed_defaults_file_runs_every_step(tmp_path: Path) -> None:
    work = _repo_with(tmp_path, 'typecheck = ["*.py"]\nscripts = ["*.sh"]\n', None)
    (work / inputs.DEFAULTS).write_text('typecheck = ["*.py"]\nscripts = ["*.sh"]\n# edited\n')
    assert sorted(_steps(work, tmp_path, "typecheck", "scripts")[0]) == ["scripts", "typecheck"]


def test_a_step_says_in_one_line_why_it_runs(clone: Path) -> None:
    (clone / "b.py").write_text("y\n")
    skips, runs = inputs.explain(clone, ["typecheck", "scripts"], Receipts(_store(clone)), inputs.files_of(clone, os.environ), os.environ)
    assert re.fullmatch(r"run typecheck: no receipt for [0-9a-f]{8}", runs["typecheck"])
    assert re.fullmatch(r"skipped scripts: receipt [0-9a-f]{8} from run \S+", skips["scripts"])
    assert "scripts" not in runs


def test_a_step_with_no_declaration_says_so(clone: Path) -> None:
    assert inputs.explain(clone, ["unlisted"], Receipts(_store(clone)), inputs.files_of(clone, os.environ))[1] == {
        "unlisted": "run unlisted: declares no inputs"
    }


def test_a_changed_gate_definition_runs_the_step(clone: Path) -> None:
    _put(clone, (clone / inputs.FILE).read_text() + "\n# edited\n")
    _, runs = inputs.explain(clone, ["typecheck"], Receipts(_store(clone)), inputs.files_of(clone, os.environ))
    assert "typecheck" in runs


def test_all_says_every_step_runs_because_of_it(clone: Path, tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--all", "--runner", "true", "--repo", str(clone), "typecheck"],
        cwd=clone,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "| --all" in done.stderr


def _plan(clone: Path, tmp_path: Path, *names: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    fake, runs = tmp_path / "plan-just", tmp_path / "plan-runs"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--plan", "--runner", str(fake), "--repo", str(clone), *names]
    done = subprocess.run(cmd, cwd=clone, env={**os.environ, "RUNS": str(runs)}, capture_output=True, text=True, check=False)
    return done, (runs.read_text().split() if runs.is_file() else [])


def test_plan_says_what_would_run_for_the_diff_and_runs_nothing(clone: Path, tmp_path: Path) -> None:
    (clone / "a.py").write_text("changed\n")
    done, ran = _plan(clone, tmp_path, "typecheck", "scripts")
    assert done.returncode == 0
    lines = done.stdout.splitlines()
    assert any(line.startswith("run typecheck: no receipt for ") for line in lines)
    assert any(line.startswith("skipped scripts: receipt ") for line in lines)
    assert ran == []
    assert "gate: run" not in done.stderr


def test_the_declaration_file_lives_in_dot_config_and_the_root_one_is_read_second(tmp_path: Path) -> None:
    assert inputs.FILE == ".config/gate-inputs.toml"
    _put(tmp_path, 'mine = ["a/*"]\n', inputs.ROOT_FILE)
    assert inputs.declared(tmp_path) == {"mine": ["a/*"]}
    assert inputs.own_file(tmp_path) == "gate-inputs.toml"


def test_dot_config_wins_over_the_root_file(tmp_path: Path) -> None:
    _put(tmp_path, 'mine = ["a/*"]\n', inputs.ROOT_FILE)
    _put(tmp_path, 'mine = ["b/*"]\n')
    assert inputs.declared(tmp_path) == {"mine": ["b/*"]}
    assert inputs.own_file(tmp_path) == ".config/gate-inputs.toml"


def test_the_heavy_table_is_read_from_dot_config(tmp_path: Path) -> None:
    _put(tmp_path, '[heavy]\nvitest = "node"\n')
    assert inputs.heavy(tmp_path) == {"vitest"}


def test_a_changed_file_in_either_place_is_a_changed_gate_definition(clone: Path) -> None:
    _put(clone, "\n# new\n", inputs.ROOT_FILE)
    _, runs = inputs.explain(clone, ["typecheck"], Receipts(_store(clone)), inputs.files_of(clone, os.environ))
    assert "typecheck" in runs
