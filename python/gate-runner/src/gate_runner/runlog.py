from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
import tempfile
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from threading import get_ident
from typing import TYPE_CHECKING

from gate_runner import history, machine_history, summary
from gate_runner.gate_lease import holder_of
from gate_runner.load import LoadWatch
from gate_runner.state import git_out, worktree_path

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from any_lease import Waiting

    from gate_runner.steps import Step

__all__ = ["KEEP_RUNS", "RunLog", "open_run", "roots"]

KEEP_RUNS = 10
SUMMARY = "summary.json"


def _run_id() -> str:
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"


def roots(repo: Path, env: Mapping[str, str]) -> list[Path]:
    if env.get("GATE_LOG_ROOT"):
        return [Path(env["GATE_LOG_ROOT"])]
    own = worktree_path(repo, env, "gate-logs")
    tag = f"{zlib.crc32(str(repo).encode()):08x}"
    temp = Path(tempfile.gettempdir()) / "gate-runner-logs" / tag
    return [own, temp] if own is not None else [temp]


@dataclass
class RunLog:
    folder: Path
    root: Path
    run: str
    repo: Path
    argv: list[str]
    runner: str
    degraded: bool = False
    steps: dict[str, dict[str, object]] = field(default_factory=dict)
    state: str = "running"
    began: float = field(default_factory=time.time)
    clock: float = field(default_factory=time.monotonic)
    watch: LoadWatch = field(default_factory=LoadWatch)
    sha: str = ""
    commit: str = ""
    tree: str = ""
    head_tree: str = ""
    examined: bool = False
    machine_path: Path | None = None
    gate_wait_seconds: float = 0.0
    queue: dict[str, object] | None = None
    label: str = ""

    def log(self, name: str) -> Path:
        return self.folder / f"{name}.log"

    def plan(self, names: Sequence[str], skipped: Mapping[str, str], why: Mapping[str, str]) -> None:
        self.queue, self.state = None, "running"
        for name in names:
            reason = skipped.get(name)
            self.steps[name] = {
                "status": "skipped" if reason is not None else "pending",
                "why": reason.removeprefix("skipped ") if reason is not None else why.get(name, "").removeprefix(f"run {name}: "),
                "seconds": 0,
                "log": str(self.log(name)),
                "rerun": shlex.join([self.runner, name]),
            }
        self.write()

    def queued(self, wait: Waiting) -> None:
        holder = holder_of(wait)
        if self.queue is not None and self.queue.get("holder") == holder:
            return
        first = self.queue.get("since") if self.queue is not None else None
        since = first if isinstance(first, float) else time.time() - wait.elapsed
        self.queue = {"state": "waiting", "for": "gate slot", "since": since, "holder": holder}
        self.state = "queued"
        self.write()

    @staticmethod
    def _ended(info: dict[str, object], now: float) -> None:
        info["ended"] = now
        ran, began = info.get("ran"), info.get("began")
        if isinstance(ran, float) and isinstance(began, float):
            info["wait"] = round(ran - began, 1)

    def launched(self, name: str) -> None:
        if name in self.steps:
            self.steps[name]["ran"] = time.time()
            self.write()

    def mark(self, name: str, status: str, seconds: int = 0, *, why: str = "") -> None:
        if name in self.steps:
            self.steps[name].update(status=status, seconds=seconds)
            now = time.time()
            if status == "running":
                self.steps[name].update(began=now)
            elif status != "pending" and "began" in self.steps[name]:
                self._ended(self.steps[name], now)
            if why:
                self.steps[name]["why"] = why
            self._detail(name)
            self.write()

    def step_finished(self, step: Step) -> None:
        self.mark(
            step.name,
            "stop" if step.stopped else ("pass" if step.returncode == 0 else "FAIL"),
            step.seconds,
            why=step.log.splitlines()[0] if step.log.startswith("not run ") else "",
        )

    def _detail(self, name: str) -> None:
        try:
            self.steps[name]["detail"] = json.loads((self.folder / f"{name}.detail.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except json.JSONDecodeError as error:
            sys.stderr.write(f"gate-runner: invalid {self.folder / f'{name}.detail.json'}; omitting step detail: {error}\n")

    def finish(self, state: str) -> None:
        self.state = state
        self.watch.stop()
        self.write()
        self.remember()
        if unwritten := self.remember_machine():
            sys.stderr.write(f"gate-runner: could not append {self.machine_path}: {unwritten.error}\n")

    def remember_machine(self) -> machine_history.Unwritten | None:
        if self.machine_path is None:
            return None
        found = machine_history.metrics(self.folder)
        metrics = found if isinstance(found, dict) else {}
        try:
            memory = json.loads((self.folder / "memory.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            memory: dict[str, object] = {}
        return machine_history.append(
            self.machine_path,
            {
                "run": self.run,
                "peak_tree_rss_bytes": memory.get("peak_tree_rss_bytes"),
                "memory_limit_bytes": memory.get("memory_limit_bytes"),
                "memory_serial_fallback": memory.get("memory_serial_fallback", False),
                "at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.began)),
                "repo": str(self.repo),
                "commit": self.commit,
                "state": self.state,
                "verdict": self.verdict,
                "seconds": self.total,
                "steps": self.steps,
                "gate_wait_seconds": self.gate_wait_seconds,
                "test_wait_seconds": metrics.get("wait_seconds", 0.0),
                "test_step_wait_seconds": metrics.get("step_wait_seconds", {}),
                "suites_run": metrics.get("suites_run"),
                "suites_total": metrics.get("suites_total"),
                "load": {"start": self.watch.start, "end": self.watch.end, "max": self.watch.top},
                "test_detail": self.steps.get("test", {}).get("detail"),
                "test_pools": machine_history.pools(self.folder),
            },
        )

    @property
    def total(self) -> int:
        return int(time.monotonic() - self.clock)

    def remember(self) -> None:
        at = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.began))

        def line(step: str, status: object, seconds: object, skip: object = "", **more: object) -> dict[str, object]:
            base = {
                "run": self.run,
                "label": self.label,
                "tree": self.tree,
                "load_start": self.watch.start,
                "load_end": self.watch.end,
                "sha": self.sha,
                "at": at,
            }
            return {**base, "step": step, "status": status, "seconds": seconds, "skip": skip, **more}

        done = {name: info for name, info in self.steps.items() if info["status"] not in ("pending", "running")}
        if not done:
            return
        rows = [
            line(name, info["status"], info["seconds"], info["why"] if info["status"] == "skipped" else "", **_times(info))
            for name, info in done.items()
        ]
        ran = sorted(name for name, info in done.items() if info["status"] != "skipped")
        history.append(self.root, [*rows, line(history.RUN, self.state, self.total, ran=ran)])

    def judged(self, noted: str | None) -> None:
        if noted:
            self.tree, self.examined = noted.split()[0], True
            self.write()

    def _outcomes(self) -> dict[str, str]:
        return {name: summary.outcome(str(info["status"]), str(info["why"])) for name, info in self.steps.items()}

    @property
    def verdict(self) -> str:
        return summary.verdict(self.state, self._outcomes())

    def skipped_unproven(self) -> list[str]:
        return [name for name, found in self._outcomes().items() if found == "skipped"]

    @property
    def missing(self) -> list[str]:
        return [name for name, found in self._outcomes().items() if found not in {"pass", "reused"}]

    def write(self) -> None:
        try:
            load = list(os.getloadavg())
        except OSError:
            load = list[float]()
        self.watch.sample()
        outcomes = self._outcomes()
        body = {
            "schema": summary.SCHEMA,
            "run": self.run,
            "state": self.state,
            "worktree": str(self.repo),
            "logs": str(self.folder),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.began)),
            "seconds": self.total,
            "gate_wait_seconds": round(self.gate_wait_seconds, 1),
            "load_average": load,
            "load_start": self.watch.start,
            "load_end": self.watch.end,
            "load_max": self.watch.top,
            "rerun": shlex.join(self.argv),
            "label": self.label,
            "queue": self.queue,
            "commit": self.commit,
            "tree": self.tree,
            "dirty": self.tree != self.head_tree if self.examined else None,
            "verdict": self.verdict,
            "expected": list(self.steps),
            "executed": [name for name, found in outcomes.items() if found in {"pass", "fail"}],
            "reused": [name for name, found in outcomes.items() if found == "reused"],
            "missing": self.missing,
            "steps": {name: {"step": name, "outcome": outcomes[name], **info} for name, info in self.steps.items()},
        }
        text = json.dumps(body, indent=2) + "\n"
        for target in (self.folder / SUMMARY, self.root / SUMMARY):
            try:
                part = target.with_name(f".{target.name}.{os.getpid()}.{get_ident()}")
                part.unlink(missing_ok=True)
                with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644), "w", encoding="utf-8") as sink:
                    sink.write(text)
                part.replace(target)
            except OSError as error:
                sys.stderr.write(f"gate-runner: could not write {target}: {error}\n")


def _times(info: Mapping[str, object]) -> dict[str, object]:
    return {name: info[name] for name in ("began", "ended", "wait") if name in info} if "ended" in info else {}


def _prune(root: Path, keep: Path) -> None:
    try:
        runs = sorted(p for p in root.iterdir() if p.is_dir() and p != keep)
    except OSError as error:
        sys.stderr.write(f"gate-runner: could not prune old logs in {root}: {error}\n")
        return
    for old in runs[: max(0, len(runs) - (KEEP_RUNS - 1))]:
        shutil.rmtree(old, ignore_errors=True)


def open_run(repo: Path, env: Mapping[str, str], *, argv: Sequence[str], runner: str) -> RunLog | None:
    run = _run_id()
    for number, root in enumerate(roots(repo, env)):
        folder = root / run
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            sys.stderr.write(f"gate-runner: could not open log root {root}: {error}; trying the next log root if available\n")
            continue
        _prune(root, folder)
        log = RunLog(
            folder,
            root,
            run,
            repo,
            list(argv),
            runner,
            degraded=number > 0,
            sha="",
            machine_path=machine_history.path(env),
            label=env.get("GATE_LABEL", "")[:80],
        )
        _name_the_commit(log, env)
        log.watch.begin()
        return log
    return None


def _name_the_commit(log: RunLog, env: Mapping[str, str]) -> None:
    commit, _, head = git_out(log.repo, env, "rev-parse", "HEAD", "HEAD^{tree}").partition("\n")
    log.sha, log.commit, log.head_tree, log.tree = commit[:7], commit, head, head
