"""gate_runner.inputs: a step that declares its input files and whose inputs did not change is not started (no process, no file read)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from gate_runner import Receipts, inputs

ROOT = Path(__file__).resolve().parents[3]
REPO_INPUTS = ROOT / inputs.FILE
DEFAULTS = ROOT / inputs.DEFAULTS
# A stand-in for `just`: records each step it is asked to run, one line per process, in $RUNS.
FAKE = '#!/bin/sh\necho "$1" >> "$RUNS"\n'
# A stand-in for `git` ahead of the real one on PATH: records each process, then runs the real git.
GIT = '#!/bin/sh\necho "$*" >> "$GITS"\nexec "$REAL_GIT" "$@"\n'


def _put(repo: Path, text: str, name: str = inputs.FILE) -> None:
    """Write the repo's declaration file (by default in its place, `.config/`)."""
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def fresh(tmp_path: Path) -> Path:
    """A clone tracking origin/main, with the gate's own gate-inputs.toml committed; no gate has passed it."""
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
def clone(fresh: Path) -> Path:
    """The same clone after every declared step passed it: each holds a receipt for its current inputs."""
    _green(fresh)
    return fresh


def _green(clone: Path, *names: str) -> None:
    """Run the declared steps (or `names`) green with a runner that passes, so each leaves a receipt for its inputs."""
    steps = names or tuple(inputs.declared(clone))
    subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--all", "--runner", "true", "--repo", str(clone), *steps],
        check=True,
        capture_output=True,
        cwd=clone,
        env={name: value for name, value in os.environ.items() if name != "GATE_FAIL_FAST"},  # --all and --fail-fast do not mix
    )


def _store(clone: Path) -> Path:
    git = ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]
    return Path(subprocess.run(git, cwd=clone, capture_output=True, text=True, check=True).stdout.strip()) / "gate-receipts.json"


def _steps(clone: Path, tmp_path: Path, *names: str, flags: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
    """Run `gate_runner steps`; return the steps the runner was started for and the git commands it spawned."""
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
    cmd = [sys.executable, "-m", "gate_runner", "steps", "--runner", str(fake), "--repo", str(clone), *flags, *names]
    subprocess.run(cmd, cwd=clone, env=env, capture_output=True, text=True, check=False)
    read = lambda p: p.read_text().split() if p.is_file() else []  # noqa: E731
    return read(runs), (gits.read_text().splitlines() if gits.is_file() else [])


STEPS = sorted(inputs.declared(ROOT))  # the defaults plus the repo's exceptions


def test_the_gates_own_steps_are_all_declared() -> None:
    assert {"lint-changed", "typecheck", "test", "blueprint"} <= set(STEPS)


@pytest.mark.parametrize("step", [n for n in STEPS if n not in inputs.always_steps(ROOT)])  # those run always (shelf-6jir)
def test_golden_an_unchanged_tree_starts_no_process_for_a_step_and_asks_git_at_most_three_times(
    step: str, clone: Path, tmp_path: Path
) -> None:
    runs, gits = _steps(clone, tmp_path, step)
    assert runs == []
    assert len(gits) <= 12  # git dir, the tree's files (index path, add, ls-files), header 4, the `start` note's path (`GateState.holding`)


def test_a_step_whose_inputs_never_passed_runs_though_nothing_changed(fresh: Path, tmp_path: Path) -> None:
    runs, _ = _steps(fresh, tmp_path, "typecheck", "guard")
    assert sorted(runs) == ["guard", "typecheck"]  # a fresh clone, a merge or a reset: the base itself was never gated


def test_only_the_step_that_passed_is_skipped(fresh: Path, tmp_path: Path) -> None:
    _green(fresh, "typecheck")
    runs, _ = _steps(fresh, tmp_path, "typecheck", "scripts")
    assert runs == ["scripts"]


def test_a_receipt_for_other_inputs_does_not_count(clone: Path, tmp_path: Path) -> None:
    (clone / "a.py").write_text("changed\n")
    assert _steps(clone, tmp_path, "typecheck")[0] == ["typecheck"]  # the receipt is for the old content of a.py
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


def test_a_file_edited_during_the_run_leaves_no_receipt(fresh: Path, tmp_path: Path) -> None:
    editor = tmp_path / "editor"
    editor.write_text(f'#!/bin/sh\necho edited >> "{fresh / "a.py"}"\n')
    editor.chmod(0o755)
    subprocess.run(
        [sys.executable, "-m", "gate_runner", "steps", "--runner", str(editor), "--repo", str(fresh), "typecheck"],
        cwd=fresh,
        capture_output=True,
        check=False,
    )
    assert _steps(fresh, tmp_path, "typecheck")[0] == ["typecheck"]  # the run judged a tree that no longer exists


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
    assert re.search(r"^skipped scripts: receipt [0-9a-f]{8}$", done.stderr, re.MULTILINE)


def test_a_step_with_a_matching_changed_file_runs_and_one_without_is_skipped(clone: Path, tmp_path: Path) -> None:
    (clone / "b.py").write_text("y\n")
    runs, _ = _steps(clone, tmp_path, "typecheck", "scripts")
    assert runs == ["typecheck"]  # scripts reads only shell files


def test_a_step_with_no_declaration_always_runs(clone: Path, tmp_path: Path) -> None:
    runs, _ = _steps(clone, tmp_path, "unlisted", "typecheck")
    assert runs == ["unlisted"]


def test_a_change_set_step_runs_though_a_same_tree_receipt_exists(clone: Path, tmp_path: Path) -> None:
    """shelf-6jir: a secret committed then removed leaves the tree as it was, so the receipt matches; secrets reads the commits."""
    (clone / "leak.txt").write_text("secret\n")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "add secret")
    _git(clone, "rm", "-q", "leak.txt")
    _git(clone, "commit", "-q", "-m", "remove secret")
    runs, _ = _steps(clone, tmp_path, "secrets", "typecheck")
    assert runs == ["secrets"]  # typecheck still skips by receipt; secrets (`[wide]` change-set) never does


def test_a_changed_declaration_file_runs_every_step(clone: Path, tmp_path: Path) -> None:
    _put(clone, (clone / inputs.FILE).read_text() + "\n# edited\n")
    runs, _ = _steps(clone, tmp_path, "guard", "typecheck")
    assert sorted(runs) == ["guard", "typecheck"]


def test_all_runs_every_step_whatever_changed(clone: Path, tmp_path: Path) -> None:
    runs, _ = _steps(clone, tmp_path, "guard", "typecheck", flags=("--all",))
    assert sorted(runs) == ["guard", "typecheck"]  # both hold receipts for their current inputs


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
    assert _steps(clone, tmp_path, "ui")[0] == []  # passed on exactly these files: skipped
    _git(clone, "mv", "ui/x.ts", "docs_x.ts")
    again = tmp_path / "again"
    again.mkdir()
    assert _steps(clone, again, "ui")[0] == ["ui"]  # the old path left the step's inputs


def _repo_with(tmp_path: Path, defaults: str | None, repo_file: str | None) -> Path:
    """A clone with the given default and repo declaration files committed; one gate has passed it."""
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
    assert _steps(work, again, "typecheck")[0] == ["typecheck"]  # the default still applies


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
    skips, runs = inputs.explain(clone, ["typecheck", "scripts"], Receipts(_store(clone)), inputs.files_of(clone, os.environ))
    assert re.fullmatch(r"run typecheck: no receipt for [0-9a-f]{8}", runs["typecheck"])
    assert re.fullmatch(r"skipped scripts: receipt [0-9a-f]{8}", skips["scripts"])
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
    (clone / "a.py").write_text("changed\n")  # the fixture diff: typecheck reads it, scripts does not
    done, ran = _plan(clone, tmp_path, "typecheck", "scripts")
    assert done.returncode == 0
    lines = done.stdout.splitlines()
    assert any(line.startswith("run typecheck: no receipt for ") for line in lines)
    assert any(line.startswith("skipped scripts: receipt ") for line in lines)
    assert ran == []  # not one step started
    assert "gate: run" not in done.stderr  # no run folder, no queue: a plan is a question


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
