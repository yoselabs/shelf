from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner.suite_results import not_judged

from gate_runner_python._toml import strs, table
from gate_runner_python.budget_recovery import cpu_note, cpu_only, isolated_args, over_ceiling, rerun_test
from gate_runner_python.stage_io import read_outcomes, say
from gate_runner_python.stage_types import Stage, stage_ok

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Mapping

    from gate_runner.machine_load import QuietMachine


@dataclass
class StageRecovery:
    command: list[str]
    cwd: Path
    env: Mapping[str, str]
    machine: QuietMachine
    execute: Callable[..., subprocess.CompletedProcess[str]]

    def recover(self, stage: Stage, folder: str) -> Stage:
        if stage_ok(stage):
            return stage
        checkpoint = _interrupted_checkpoint(stage, folder)
        if checkpoint is None or not self.machine.sample(say):
            return stage
        self.machine.wait(say)
        failures = {node: value for node, value in table(checkpoint.get("failed")).items() if isinstance(value, str)}
        pending: set[str] = set()
        unfinished: set[str] = set()
        for nodeid in strs(checkpoint.get("active")):
            found, deferred = self.judge(nodeid)
            failures.update(found)
            if deferred:
                pending.add(nodeid)
                if deferred == "unfinished":
                    unfinished.add(nodeid)
        return self._record(stage, folder, checkpoint, (failures, pending, unfinished))

    def _record(
        self,
        stage: Stage,
        folder: str,
        checkpoint: dict[str, object],
        verdict: tuple[dict[str, str], set[str], set[str]],
    ) -> Stage:
        failures, pending, unfinished = verdict
        manifest = read_outcomes(f"{folder}/{stage.name}.lanes.json") or {}
        selected = strs(manifest.get("selected"))
        ran = set(strs(checkpoint.get("finished"))) | set(strs(checkpoint.get("active")))
        located = all((self.cwd / node.split("::")[0]).resolve().is_file() for node in failures.keys() | pending)
        complete = "selected" in manifest and set(selected) <= ran and located
        Path(f"{folder}/{stage.name}.outcomes.json").write_text(
            json.dumps(
                {
                    "clean": complete,
                    "complete": complete,
                    "closed": complete,
                    "maxfail": False,
                    "selected": len(selected),
                    "selected_files": sorted({str((self.cwd / node.split("::")[0]).resolve()) for node in selected}),
                    "recovered": sorted(strs(checkpoint.get("active"))),
                    "failed": sorted(failures),
                    "bad": sorted({str(self.cwd / node.split("::")[0]) for node in failures.keys() | pending}),
                    "not_judged": sorted(pending),
                    "unfinished": sorted(unfinished),
                }
            ),
            encoding="utf-8",
        )
        return Stage(stage.name, int(bool(failures or unfinished or not complete)), stage.seconds, None)

    def judge(self, nodeid: str) -> tuple[dict[str, str], str]:
        command = isolated_args(self.command, [])
        if any(word.startswith(("-n", "--numprocesses")) for word in [*self.command, *self.env.get("PYTEST_ADDOPTS", "").split()]):
            command += ["-n", "0"]
        start = self.machine.begin(say)
        done, failures, budget, cost = rerun_test(nodeid, command, cwd=self.cwd, execute=self.execute, env=self.env)
        loaded = self.machine.finish(start, say)
        if loaded and "gate_unfinished" in budget:
            say(f"{nodeid}: not judged, machine overloaded, run again")
            return {}, "unfinished"
        if cpu_only(done, failures, budget, nodeid):
            if over_ceiling(cost):
                failures[nodeid] += "; over twice the limit"
                say(f"{nodeid}: {failures[nodeid]}")
            elif loaded and cost is not None:
                note = f"{nodeid}: not judged: machine overloaded; {cpu_note(cost)}"
                say(note)
                not_judged(self.env, note)
                return {}, "cpu"
        say(done.stdout + done.stderr)
        if done.returncode:
            return failures or {nodeid: "isolated rerun failed"}, ""
        return {}, ""


def _interrupted_checkpoint(stage: Stage, folder: str) -> dict[str, object] | None:
    checkpoint = read_outcomes(f"{folder}/{stage.name}.budget.json.active")
    outcomes = read_outcomes(f"{folder}/{stage.name}.outcomes.json")
    if checkpoint is None or outcomes is not None:
        return None
    if stage.stopped in {"stopped", "rss"}:
        return None
    if stage.stopped is None and stage.returncode != 1 and (stage.returncode or 0) >= 0:
        return None
    return checkpoint if _recoverable(checkpoint) else None


def _recoverable(checkpoint: dict[str, object]) -> bool:
    active = set(strs(checkpoint.get("active")))
    return (
        bool(active)
        and not (active & table(checkpoint.get("failed")).keys())
        and not (set(strs(checkpoint.get("pending"))) - active)
        and not strs(checkpoint.get("collect_failed"))
    )
