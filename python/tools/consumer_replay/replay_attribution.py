from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import consumer_smoke
import replay_scratch
import replay_steps

if TYPE_CHECKING:
    from replay_model import ConsumerResult, Trial

NEW = "new with this release"
OLD = "already failing without it"
UNKNOWN = "unknown"
SLOW = "unknown (timed out; rerun on a quieter machine)"


def attribute(repo: Path, commit: str, result: ConsumerResult, trial: Trial) -> None:
    causes: list[dict[str, str]] = []
    result["causes"] = causes
    if not result["flags"]:
        return
    if any(flag.startswith(("no digest", "plan is not empty", "no shelf pin")) for flag in result["flags"]):
        causes.extend({"failure": flag, "cause": NEW} for flag in result["flags"])
        return
    failures = gate_failures(result, trial.consumer.project, causes)
    if not failures:
        return
    baselines, problem = baseline(repo, commit, failures, trial, result=result)
    for name, candidate in failures.items():
        control: dict[str, object] | None = baselines.get(name)
        if control is None:
            control = {"name": f"baseline:{name}", "recipe": replay_steps.forced(name), "exit": None, "tail": [problem]}
            result["steps"].append(control)
        causes.extend(compare(name, candidate, control, problem))


def gate_failures(result: ConsumerResult, project: str, causes: list[dict[str, str]]) -> dict[str, dict[str, object]]:
    failures: dict[str, dict[str, object]] = {}
    for step in result["steps"]:
        if not step["exit"]:
            continue
        text = replay_steps.output(step)
        names: list[str] = replay_steps.failed(text, project)
        engine_error = engine_failure(names, text)
        if engine_error:
            names = []
        if names:
            failures.update((name, step) for name in names)
        elif step["name"] != "plan":
            causes.append({"failure": str(step["name"]), "cause": uncompared_cause(step, engine_error=engine_error)})
    return failures


def uncompared_cause(step: dict[str, object], *, engine_error: bool) -> str:
    if engine_error:
        return NEW
    if step.get("applied") or step["name"] in {"check", "preview", "plan-after"} or step["exit"] in {124, 130}:
        return UNKNOWN
    return NEW


def engine_failure(names: list[str], text: str) -> bool:
    return not any(test_step(name) for name in names) and any(
        marker in text for marker in ("Traceback (most recent call last)", "BlueprintError")
    )


def test_step(name: str) -> bool:
    leaf = name.rsplit("::", 1)[-1]
    return "test" in leaf or "browser" in leaf


def baseline(
    repo: Path, commit: str, failures: dict[str, dict[str, object]], trial: Trial, *, result: ConsumerResult
) -> tuple[dict[str, dict[str, object]], str]:
    steps: dict[str, dict[str, object]] = {}
    problem = ""
    with replay_scratch.scratch() as tmp:
        tree = Path(tmp) / "tree"
        added = False
        try:
            consumer_smoke.git(repo, "worktree", "prune", check=False)
            consumer_smoke.git(repo, "worktree", "add", "--detach", str(tree), commit)
            added = True
            run_baseline(tree, failures, trial, steps=steps, result=result)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            problem = str(error)
        finally:
            if added:
                consumer_smoke.git(repo, "worktree", "remove", "--force", str(tree), check=False)
                consumer_smoke.git(repo, "worktree", "prune", check=False)
    return steps, problem


def run_baseline(
    tree: Path, failures: dict[str, dict[str, object]], trial: Trial, *, steps: dict[str, dict[str, object]], result: ConsumerResult
) -> None:
    env = {"MISE_TRUSTED_CONFIG_PATHS": str(tree.resolve())}
    if trial.commands.mode == "preview":
        env["GATE_SLOTS"] = "0"
    setup = tree / ".config" / "blueprint" / "workspace-init"
    if setup.is_file():
        step, _ = trial.run("baseline:setup", ("sh", ".config/blueprint/workspace-init"), tree, env)
        result["steps"].append(step)
        if step["exit"]:
            message = "baseline setup failed"
            raise ValueError(message)
    for name in failures:
        step = baseline_step(tree, name, trial, env)
        step["recipe"] = replay_steps.forced(name)
        result["steps"].append(step)
        steps[name] = step


def baseline_step(tree: Path, name: str, trial: Trial, env: dict[str, str]) -> dict[str, object]:
    try:
        with replay_steps.command(tree, [replay_steps.forced(name)], trial.commands.steps, trial.commands.mode) as argv:
            step, _ = trial.run(f"baseline:{name}", argv, tree, env)
    except (OSError, ValueError) as error:
        return {"name": f"baseline:{name}", "exit": 2, "tail": [str(error)]}
    return step


def unavailable(step: dict[str, object] | None) -> bool:
    if step is None or step["exit"] in {None, 124, 130, 2, 70, 75, 127}:
        return True
    text = replay_steps.output(step)
    stopped = re.search(r"^(?:FAIL .+ \(exit (?:2|70|75|124|127|130|137|143|-\d+)\)|stop\s|SKIP )", text, re.MULTILINE)
    phrases = ("does not contain a recipe", "does not contain recipe", "Unknown recipe", "the replay is stopping", "gate: not judged")
    return bool(stopped) or any(phrase in text for phrase in phrases)


def compare(name: str, candidate: dict[str, object], control: dict[str, object] | None, problem: str) -> list[dict[str, str]]:
    cause = UNKNOWN if unavailable(control) else NEW if control and not control["exit"] else OLD
    tests = replay_steps.test_ids(candidate, name) if test_step(name) else set()
    old_tests = replay_steps.test_ids(control, name) if control else set()
    if tests:
        slow = replay_steps.timed_out_tests(candidate, name)
        return [
            {"failure": f"{name}:{test}", "cause": finding_cause(cause, test, old_tests, slow), "baseline": f"baseline:{name}"}
            for test in sorted(tests)
        ]
    if cause == OLD:
        cause += " (findings not compared)"
    return [{"failure": name, "cause": cause, "baseline": f"baseline:{name}", "detail": problem}]


def finding_cause(cause: str, test: str, old: set[str], slow: set[str]) -> str:
    found = cause if cause != OLD else OLD if test in old else NEW if old else f"{OLD} (findings not compared)"
    return SLOW if found == NEW and test in slow else found
