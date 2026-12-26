from __future__ import annotations

import json
import os
import shlex
import shutil
import tempfile
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner import history
from gate_runner.load import LoadWatch
from gate_runner.state import head_sha, worktree_path

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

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

    def log(self, name: str) -> Path:
        return self.folder / f"{name}.log"

    def plan(self, names: Sequence[str], skipped: Mapping[str, str], why: Mapping[str, str]) -> None:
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

    def mark(self, name: str, status: str, seconds: int = 0) -> None:
        if name in self.steps:
            self.steps[name].update(status=status, seconds=seconds)
            self._detail(name)
            self.write()

    def _detail(self, name: str) -> None:
        try:
            self.steps[name]["detail"] = json.loads((self.folder / f"{name}.detail.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return

    def finish(self, state: str) -> None:
        self.state = state
        self.watch.stop()
        self.write()
        self.remember()

    @property
    def total(self) -> int:
        return int(time.monotonic() - self.clock)

    def remember(self) -> None:
        at = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.began))

        def line(step: str, status: object, seconds: object, skip: object = "", **more: object) -> dict[str, object]:
            base = {"run": self.run, "load_start": self.watch.start, "load_end": self.watch.end, "sha": self.sha, "at": at}
            return {**base, "step": step, "status": status, "seconds": seconds, "skip": skip, **more}

        done = {name: info for name, info in self.steps.items() if info["status"] not in ("pending", "running")}
        if not done:
            return
        rows = [
            line(name, info["status"], info["seconds"], info["why"] if info["status"] == "skipped" else "") for name, info in done.items()
        ]
        ran = sorted(name for name, info in done.items() if info["status"] != "skipped")
        history.append(self.root, [*rows, line(history.RUN, self.state, self.total, ran=ran)])

    def write(self) -> None:
        try:
            load = list(os.getloadavg())
        except OSError:
            load = list[float]()
        self.watch.sample()
        body = {
            "run": self.run,
            "state": self.state,
            "worktree": str(self.repo),
            "logs": str(self.folder),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.began)),
            "seconds": self.total,
            "load_average": load,
            "load_start": self.watch.start,
            "load_end": self.watch.end,
            "load_max": self.watch.top,
            "rerun": shlex.join(self.argv),
            "steps": {name: {"step": name, **info} for name, info in self.steps.items()},
        }
        text = json.dumps(body, indent=2) + "\n"
        for target in (self.folder / SUMMARY, self.root / SUMMARY):
            try:
                part = target.with_name(f".{target.name}.{os.getpid()}")
                part.write_text(text, encoding="utf-8")
                part.replace(target)
            except OSError:
                continue


def _prune(root: Path, keep: Path) -> None:
    try:
        runs = sorted(p for p in root.iterdir() if p.is_dir() and p != keep)
    except OSError:
        return
    for old in runs[: max(0, len(runs) - (KEEP_RUNS - 1))]:
        shutil.rmtree(old, ignore_errors=True)


def open_run(repo: Path, env: Mapping[str, str], *, argv: Sequence[str], runner: str) -> RunLog | None:
    run = _run_id()
    for number, root in enumerate(roots(repo, env)):
        folder = root / run
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        _prune(root, folder)
        log = RunLog(folder, root, run, repo, list(argv), runner, degraded=number > 0, sha=head_sha(repo, env))
        log.watch.begin()
        return log
    return None
