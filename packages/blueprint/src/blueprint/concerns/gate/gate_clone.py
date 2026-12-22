"""Gate clone: owning domain checks and evidence."""

from __future__ import annotations

import logging
import re
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import audit_clone, gate_graph, node_gate
from blueprint.concerns.gate.gate_lfs import LFS_PACKAGE, uses_lfs
from blueprint.model import (
    Context,
    Finding,
    FixedBy,
    Verdict,
    failing,
    not_checked,
    not_set_up,
    passing,
)
from blueprint.model_walk import python_folder
from blueprint.tools import mise as mise_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Generator


HEAD_TREE = "HEAD clone"  # pass 1: the committed tree, the one the row passes on
SNAPSHOT_TREE = "working tree snapshot"  # pass 2, only when HEAD fails and files are uncommitted: the owner's uncommitted result

# Apply's verification sets this in the env it audits with (shelf-nbmm.167): apply never commits, so a HEAD clone tests the tree from
# before the apply; the one pass that matters is on the working tree it left.
TREE_ENV = "BLUEPRINT_CLEAN_CLONE_TREE"
WORKING_TREE = "working-tree"

# Match gate_runner.heartbeat.HEARTBEAT without adding a runtime dependency to the audit engine.
_CLONE_HEARTBEAT = 30.0


def _clone_notice(line: str) -> None:
    try:
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
    except (OSError, ValueError) as error:
        logging.getLogger(__name__).debug("clone notice unavailable: %s", error)


@dataclass
class _CloneStage:
    name: str
    started: float
    passed: bool = False

    def heartbeat(self, stopped: threading.Event) -> None:
        while not stopped.wait(_CLONE_HEARTBEAT):
            _clone_notice(f"stage {self.name}: still running {round(time.monotonic() - self.started)}s")


@dataclass
class _CloneTimings:
    """The stage seconds of one pass; `tree` names what the pass checks ("" for the HEAD clone, the first pass)."""

    tree: str = ""
    stages: list[tuple[str, float]] = field(default_factory=list)

    @contextmanager
    def stage(self, name: str) -> Generator[_CloneStage]:
        start = time.monotonic()
        shown = "check" if name == "gate" else name
        stage = _CloneStage(f"{self.tree} {shown}" if self.tree else shown, start)
        stopped = threading.Event()
        monitor = threading.Thread(target=stage.heartbeat, args=(stopped,), daemon=True)
        monitor.start()
        try:
            yield stage
        finally:
            seconds = time.monotonic() - start
            stopped.set()
            monitor.join(timeout=5)
            self.stages.append((name, seconds))
            _clone_notice(f"stage {stage.name}: {'pass' if stage.passed else 'fail'} {round(seconds)}s")

    def finding(self, finding: Finding) -> Finding:
        return replace(finding, evidence=f"{finding.evidence}; {self.told()}")

    def told(self) -> str:
        """`HEAD clone stages: clone 2s, check 260s`: which tree, and what each stage cost."""
        stages = ", ".join(f"{name} {round(seconds)}s" for name, seconds in self.stages)
        return f"{self.tree or HEAD_TREE} stages: {stages}"


# The runner's own trailer (`make: *** [check] Error 2`, "error: Recipe `lint` failed on line 9 ...") names no cause.
_RUNNER_LINE = re.compile(r"^error: [Rr]ecipe `")


def _cause(done: subprocess.CompletedProcess[str]) -> str:
    """The last line of the failing run's output that the runner did not write itself; stderr first, it carries the error."""
    for stream in (done.stderr, done.stdout):
        lines = [line.strip() for line in stream.splitlines() if line.strip() and not _RUNNER_LINE.match(line.strip())]
        if lines:
            return lines[-1]
    return "no output"


_FAILED_STEPS = re.compile(r"^gate: failed: (.+)$", re.MULTILINE)
LOG_LINES = 20  # lines of a failing step's log the row shows


def failed_steps(done: subprocess.CompletedProcess[str]) -> tuple[list[str], str]:
    """The steps the gate said failed (`gate: failed: lint test`) and the first lines of each one's log (`--- lint` blocks), as text."""
    text = f"{done.stdout}\n{done.stderr}"
    named = _FAILED_STEPS.findall(text)
    names = named[-1].split() if named else []
    logs = []
    for name in names:
        block = re.search(rf"^--- {re.escape(name)}\n(.*?)(?=^--- |^gate: |\Z)", text, re.MULTILINE | re.DOTALL)
        lines = [line for line in (block.group(1) if block else "").splitlines() if line.strip()]
        logs.append(f"--- {name}\n" + "\n".join(lines[:LOG_LINES]) if lines else f"--- {name}\n(no log)")
    return names, "\n".join(logs)


# What gate-runner says when it waited behind other sessions' gates on this machine (gate_lease: `got the gate slot after 12.3s`).
_QUEUE_WAIT = re.compile(r"got (?:the gate|a heavy|a test) slot after (\d+(?:\.\d+)?)s")
_SKIPPED_STEP = re.compile(r"^gate \S+: skipped \(", re.MULTILINE)


def queued_seconds(done: subprocess.CompletedProcess[str]) -> int:
    """The seconds the clone's gate logged waiting for a machine-wide slot: other sessions' time, not this repo's."""
    return round(sum(float(n) for n in _QUEUE_WAIT.findall(f"{done.stdout}\n{done.stderr}")))


def _warm_note(done: subprocess.CompletedProcess[str]) -> str:
    """Step receipts are shared across worktrees, so a clone can skip steps: such a run is warm, a poor baseline."""
    skipped = len(_SKIPPED_STEP.findall(f"{done.stdout}\n{done.stderr}"))
    return f"; warm: {skipped} step(s) skipped by receipts, not a cold baseline" if skipped else ""


def _timed_out_after(ctx: Context, argv: tuple[str, ...]) -> float | None:
    """The limit `argv` outlived, when its run was killed for time (Context.run records it); None when the program is missing."""
    return next((seconds for found, seconds in reversed(ctx.timeouts) if found == argv), None)


def _timed_out(what: str, seconds: float, fix: str, *, queue_note: str) -> Finding:
    """A run that outlived its limit judged nothing: machine state (load, a stalled network, a queue), not a verdict on the repo."""
    return not_checked(
        f"{what} timed out after {seconds:g}s: the limit stopped the run, it is not a verdict on the repo{queue_note}",
        f"{fix}; rerun on an idle machine, `BLUEPRINT_TIMEOUT=<seconds>` raises every limit of the audit",
        FixedBy.OWNER,
    )


# The killed gate's own output (with its `got the gate slot after Ns` line) is lost with it, so the queue cannot be subtracted.
_GATE_QUEUE_NOTE = "; time queued behind other sessions' gates counts toward it, run `just check` in the repo to see its queue line"


def _judge_clone(done: subprocess.CompletedProcess[str] | None, took: int, budget: object, ctx: Context) -> Finding:
    if done is None:
        limit = _timed_out_after(ctx, (gate_graph.just_command(ctx), "check"))
        if limit is None:
            return failing("`just check` could not start in a fresh clone: `just` is not installed", "install the pinned `just`")
        return _timed_out("`just check` in a fresh clone", limit, "find the step that hangs", queue_note=_GATE_QUEUE_NOTE)
    if done.returncode != 0:
        names, logs = failed_steps(done)
        step = f"step {', '.join(names)} " if names else ""
        shown = f"\n{logs}" if logs else ""
        return failing(
            f"`just check` {step}fails in a fresh clone ({took}s): {_cause(done)}{shown}",
            "make the gate pass from a clean checkout (a clone of a worktree also needs MISE_TRUSTED_CONFIG_PATHS set for bd's mise shim)",
        )
    queued = queued_seconds(done)
    ran = took - queued  # the budget is this repo's own time: the wait behind other sessions' gates is not charged to it
    shown = f"{took}s, of which queued {queued}s" if queued else f"{took}s"
    warm = _warm_note(done)
    if not isinstance(budget, int):
        return not_set_up(
            f"fresh-clone gate passed in {shown}; no budget recorded{warm}",
            f"record `clean-clone-seconds = {took * 2}` under [settings] in .config/blueprint.toml",
            FixedBy.AUTO,
        )
    if ran > budget:
        # The load is context for the owner's call (a busy machine reads as a slow gate), never a threshold.
        return failing(
            f"fresh-clone gate took {shown}, budget {budget}s (queue excluded), this machine's {_load_average(ctx)}{warm}",
            f"speed the gate up, or with the owner raise `clean-clone-seconds` under [settings] in .config/blueprint.toml "
            f"(`{took * 2}` is twice this run; rerun on an idle machine first, the load above is this run's)",
            FixedBy.OWNER,
        )
    return passing(f"fresh-clone gate passed in {shown} (budget {budget}s{', queue excluded' if queued else ''}){warm}")


# `uptime` on macOS ("load averages: 2.31 2.05 1.90") and Linux ("load average: 0.08, 0.03, 0.05"): the 1-minute first.
_LOAD_AVERAGE = re.compile(r"load averages?:\s*([\d.]+)")


def _load_average(ctx: Context) -> str:
    """This machine's 1-minute load average, or that it could not be read: context for an over-budget gate."""
    done = ctx.run_fresh("uptime", timeout=30)
    found = _LOAD_AVERAGE.search(done.stdout) if done is not None and done.returncode == 0 else None
    return f"load average {found.group(1)}" if found else "load average unavailable (`uptime` did not answer)"


# What a fresh clone needs before its gate can run, in order: until `mise trust` every mise shim refuses (uv
# included), and a beads repo's database is not in git, it is pulled from refs/dolt/data (shelf-45k, 8q7).
_FRESH_CLONE_STEPS = (
    # Not a silent trust of the owner's config (shelf-nbmm.3): it runs with cwd = the temp clone, so it trusts that throwaway
    # path only, committed content the owner already vouched for by committing it. The owner's checkout is never trusted here.
    (mise_tool.CONFIG, ("mise", "trust", "--yes", ".")),
    (mise_tool.CONFIG, ("mise", "install", "--locked")),
    # The stack's sync once, before the gate's parallel steps each start building the same environment at once.
    (uv_tool.LOCK, ("uv", "sync", "--locked")),
    (".beads/config.yaml", ("bd", "bootstrap", "--yes")),
)


_OTHER_TRANSPORT = tuple(
    {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{to}.insteadOf", "GIT_CONFIG_VALUE_0": frm}
    for to, frm in (("git@github.com:", "https://github.com/"), ("https://github.com/", "ssh://git@github.com/"))
)


def _step_fix(argv: tuple[str, ...]) -> str:
    """What to do for the step that failed: the after-clone steps run in order, and each needs the one before it."""
    if argv[0] == "mise":
        return "run `mise trust --yes && mise install --locked` in the clone: until the config is trusted every mise shim (uv, bd) refuses"
    if argv[0] == "bd":
        return (
            "run `bd bootstrap --yes` in the clone (after `mise trust --yes`, or the bd shim says `config not trusted`); if it fails "
            "on the "
            "transport, `sync.remote` in .beads/config.yaml may name ssh on an https-only machine or the reverse"
        )
    if argv[0] == "pnpm":
        return "run `pnpm install --frozen-lockfile` in the node folder of a new clone: the lockfile must match its package.json"
    return "make the documented after-clone steps work on a new clone"


def _clone_env(ctx: Context) -> dict[str, str]:
    """The env a clone's steps and gate run in: no BD_*/BEADS_* from the shell (BEADS_DIR sends bd to another checkout's
    database, backlog.no-local-override's reason), metrics off."""
    kept = {k: v for k, v in ctx.env.items() if not k.startswith(("BD_", "BEADS_"))}
    return {**kept, "BD_DISABLE_METRICS": "1"}


def _kept_logs(ctx: Context) -> dict[str, str]:
    """Where the clone's gate writes its step logs: under the repo's own git dir, so a failing step's log path, printed after the
    throwaway clone is deleted, still exists (shelf-nbmm.190). Empty when the repo has no git dir to keep them in."""
    dot_git = ctx.repo / ".git"
    if dot_git.is_file():  # a linked worktree: `.git` is a pointer file, `gitdir: <path>`
        pointer = dot_git.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
        git_dir = (ctx.repo / pointer).resolve()
    elif dot_git.is_dir():
        git_dir = dot_git
    else:
        return {}
    root = git_dir / "gate-logs" / "blueprint-verify"
    root.mkdir(parents=True, exist_ok=True)
    return {"GATE_LOG_ROOT": str(root)}


NO_SYSTEM_MISE_CONFIG = "/nonexistent/mise/config.toml"


def _fresh_clone_steps(ctx: Context, clone: Path, timings: _CloneTimings) -> Finding | None:
    """Run each step the clone's files call for; the first that fails is the finding."""
    # The user's and the machine's mise configs (`/etc/mise/config.toml` on NixOS) pin `latest` tools that `--locked` refuses.
    # A missing path, not the null device: mise 2026.12 refuses `/dev/null` as "unknown config file type".
    env = {
        **_clone_env(ctx),
        "MISE_IGNORED_CONFIG_PATHS": str(Path(ctx.env["HOME"]) / ".config" / "mise"),
        "MISE_SYSTEM_CONFIG_FILE": NO_SYSTEM_MISE_CONFIG,
    }
    node = tuple(node_gate.INSTALL.split())
    # The stack's own steps run where its manifest sits: `backend/` for a Python stack below the root (ADR 0034). A node folder's
    # frozen install comes after the uv sync, in its folder: the same command the workspace init and the gate's install recipe run.
    steps = [(m, a, clone / (python_folder(clone) or ".") if m == uv_tool.LOCK else clone) for m, a in _FRESH_CLONE_STEPS]
    steps += [(node_gate.LOCKFILE, node, clone / f) for f in node_gate.install_folders(clone)]
    for marker, argv, folder in steps:
        if not (folder / marker).is_file() and not (folder / ".config" / marker).is_file():
            continue
        with timings.stage(" ".join(argv[:2])) as stage:
            done = ctx.run(*argv, cwd=folder, timeout=600, env=env)
            if argv[0] == "bd" and done is not None and done.returncode != 0:
                # The committed sync.remote may name the transport this machine lacks (https on an SSH-only box, ssh in CI).
                for rewrite in _OTHER_TRANSPORT:
                    done = ctx.run(*argv, cwd=folder, timeout=600, env={**env, **rewrite})
                    if done is not None and done.returncode == 0:
                        break
            stage.passed = done is not None and done.returncode == 0
        if done is None and (limit := _timed_out_after(ctx, argv)) is not None:
            return _timed_out(f"fresh-clone step `{' '.join(argv)}`", limit, _step_fix(argv), queue_note="")
        if done is None or done.returncode != 0:
            why = "not installed" if done is None else _cause(done)
            return failing(f"fresh-clone step `{' '.join(argv)}` failed: {why}", _step_fix(argv))
    return None


def clean_clone(ctx: Context) -> Finding:
    """Clone HEAD into a temp dir and run `just check` there, timed.

    When HEAD fails and the working tree holds uncommitted changes, the same run on a snapshot of the working tree tells
    "commit to verify" (mid-remediation, shelf-83g) from a real failure; the row passes only on HEAD.
    """
    if ctx.git("rev-parse", "HEAD") is None:
        return not_checked("no commit to clone")
    seconds = ctx.settings.clean_clone_seconds
    budget = round(seconds) if seconds is not None else None
    if ctx.env.get(TREE_ENV) == WORKING_TREE:
        return _working_tree_pass(ctx, budget)
    timings = _CloneTimings()
    with tempfile.TemporaryDirectory(prefix="blueprint-clone-") as tmp:
        with timings.stage("clone") as stage:
            clone = audit_clone.clone_head(ctx, Path(tmp))
            stage.passed = clone is not None and clone.returncode == 0
        if clone is None or clone.returncode != 0:
            return timings.finding(not_checked("could not clone the repository"))
        lfs_failed = None
        if uses_lfs(ctx):
            with timings.stage("lfs") as stage:
                lfs_failed = _pull_lfs(ctx, Path(tmp))
                stage.passed = lfs_failed is None
        judged = timings.finding(lfs_failed) if lfs_failed is not None else _gate_in(ctx, Path(tmp), budget, timings)
    uncommitted = [
        line[3:] for line in (ctx.git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=all") or "").splitlines()
    ]
    # A second pass tells "commit to verify" from a real failure; over budget is the box's load, not a red gate (FixedBy.OWNER).
    if judged.verdict is not Verdict.FAILING or judged.fixed_by is FixedBy.OWNER or not uncommitted:
        return judged
    return _commit_to_verify(ctx, judged, budget, uncommitted)


def _commit_to_verify(ctx: Context, judged: Finding, budget: object, uncommitted: list[str]) -> Finding:
    """The second pass, on the working tree, when HEAD's gate is red and files are uncommitted."""
    with tempfile.TemporaryDirectory(prefix="blueprint-snapshot-") as tmp:
        if not audit_clone.snapshot(ctx, Path(tmp)):
            return judged
        snapshot_timings = _CloneTimings(tree=SNAPSHOT_TREE)
        why = judged.evidence.splitlines()[0]
        _clone_notice(f"second pass on the {SNAPSHOT_TREE}: the {HEAD_TREE} failed ({why}) and files are uncommitted")
        if _gate_in(ctx, Path(tmp), budget, snapshot_timings).verdict is Verdict.FAILING:
            both = f"{judged.evidence}; second pass, a different tree ({SNAPSHOT_TREE}, run because uncommitted files exist): also failed"
            return replace(judged, evidence=f"{both}; {snapshot_timings.told()}")
    named = ", ".join(uncommitted[:5]) + (f" and {len(uncommitted) - 5} more" if len(uncommitted) > 5 else "")
    return not_checked(
        f"{judged.evidence}; second pass, a different tree ({SNAPSHOT_TREE}, run because {HEAD_TREE} failed and files are "
        f"uncommitted): the working tree passes: commit to verify (uncommitted: {named}); {snapshot_timings.told()}",
        "commit the changes on the owner's yes and re-run the audit; a file the gate needs but nobody commits belongs in the gate",
        FixedBy.OWNER,
    )


def _working_tree_pass(ctx: Context, budget: object) -> Finding:
    """The one pass of apply's verification: `just check` in a fresh copy of the working tree, as apply left it."""
    timings = _CloneTimings(tree=SNAPSHOT_TREE)
    with tempfile.TemporaryDirectory(prefix="blueprint-snapshot-") as tmp:
        if not audit_clone.snapshot(ctx, Path(tmp)):
            return not_checked("could not copy the working tree into a fresh clone", "make `git ls-files` and `git commit` work here")
        return _gate_in(ctx, Path(tmp), budget, timings)


def _pull_lfs(ctx: Context, clone: Path) -> Finding | None:
    """The clone skipped the LFS smudge; fetch the real files so the gate does not run on pointers."""
    version = ctx.run("git", "lfs", "version")
    if version is None or version.returncode != 0:
        return not_checked("the repo uses LFS and git-lfs is not installed: the fresh clone holds pointers, not files", LFS_PACKAGE)
    done = ctx.run("git", "lfs", "pull", cwd=clone, timeout=1800, env={**ctx.env, "GIT_LFS_SKIP_SMUDGE": "1"})
    if done is None or done.returncode != 0:
        why = "timed out" if done is None else _cause(done)
        return not_checked(
            f"the repo uses LFS and `git lfs pull` in the fresh clone failed: {why}", "make `git lfs pull` work from a new clone"
        )
    return None


def _gate_in(ctx: Context, folder: Path, budget: object, timings: _CloneTimings | None = None) -> Finding:
    """The after-clone steps, then the gate, in `folder`, timed against the recorded budget."""
    timings = timings or _CloneTimings()
    start = time.monotonic()  # the budget covers the after-clone steps and the gate, as recorded before stage timings existed
    if (failed := _fresh_clone_steps(ctx, folder, timings)) is not None:
        return timings.finding(failed)
    with timings.stage("gate") as stage:
        done = ctx.run(gate_graph.just_command(ctx), "check", cwd=folder, timeout=3600, env={**_clone_env(ctx), **_kept_logs(ctx)})
        stage.passed = done is not None and done.returncode == 0
    return timings.finding(_judge_clone(done, round(time.monotonic() - start), budget, ctx))
