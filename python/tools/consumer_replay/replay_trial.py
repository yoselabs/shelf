from __future__ import annotations

import re
from typing import TYPE_CHECKING

import replay_steps

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from replay_model import ConsumerResult, Trial

DIGEST = re.compile(r"^Digest: (\w+)$", re.MULTILINE)
PLAN_EMPTY = re.compile(r"^State: (?:current|failing)\b.*^\s+nothing to write$", re.MULTILINE | re.DOTALL)
CLONE_PASSED = re.compile(
    r"^apply: verify: gate\.clean-clone: fresh-clone gate passed in \d+s"
    r"(?:, of which queued \d+s)? \(budget \d+s(?:, queue excluded)?\)"
    r"(?:; warm: \d+ step\(s\) skipped by receipts, not a cold baseline)?"
    r"(?:; working tree snapshot stages: [^\r\n]+)?$",
    re.MULTILINE,
)


def run(tree: Path, trial: Trial, env: dict[str, str], *, reused: bool = False) -> ConsumerResult:
    result: ConsumerResult = {"steps": [], "flags": []}
    engine = trial.commands.engine(trial.candidate)
    engine_env = {**env, "BLUEPRINT_TIMEOUT": str(trial.limit), **engine_python(tree, trial.consumer.project)}

    def go(name: str, argv: Sequence[str]) -> str | None:
        step, out = trial.run(name, argv, tree, engine_env)
        result["steps"].append(step)
        if name == "apply":
            step["applied"] = bool(replay_steps.APPLIED.search(out))
        if step["exit"] and name != "plan":
            result["flags"].append(failure(name, step, out, trial.consumer.project))
            if trial.commands.mode != "preview" or not step.get("applied"):
                return None
        return out

    first = go("plan", (*engine, "--repo", "."))
    if reused and not reusable_plan(result, first):
        return result
    result["upgrade_reused"] = reused
    digest = DIGEST.search(first or "")
    if not digest:
        lines = " | ".join((first or "no output").strip().splitlines()[-4:])
        result["flags"].append(f"no digest in the first plan (exit {result['steps'][0]['exit']}), nothing could be approved: {lines}")
        return result
    applied = bool(PLAN_EMPTY.search(first or "")) and trial.commands.mode != "upgrade"
    apply_output = ""
    if not applied:
        output = go("apply", (*engine, "apply", "--approve", digest[1], "--repo", "."))
        apply_output = output or ""
        applied = output is not None
        after = go("plan-after", (*engine, "--repo", ".")) if applied and not result["flags"] else None
        if after is not None and not PLAN_EMPTY.search(after):
            result["flags"].append("plan is not empty after apply")
    if applied:
        commit_hooks(tree, trial, go)
        result["upgrade_ready"] = upgrade_complete(tree, trial, result, reused=reused)
        finish(tree, trial, env, result, apply_output)
    return result


def commit_hooks(tree: Path, trial: Trial, go: Callable[[str, Sequence[str]], str | None]) -> None:
    config = ".config/pre-commit-config.yaml"
    if not (tree / config).is_file():
        config = ".pre-commit-config.yaml"
    if trial.commands.mode == "trial" and (tree / config).is_file() and go("stage-upgrade", ("git", "add", "-A", "--", ".")) is not None:
        go("commit-hooks", ("prek", "run", "-c", config, "--hook-stage", "pre-commit"))


def reusable_plan(result: ConsumerResult, first: str | None) -> bool:
    return not result["steps"][0]["exit"] and bool(PLAN_EMPTY.search(first or ""))


def upgrade_complete(tree: Path, trial: Trial, result: ConsumerResult, *, reused: bool) -> bool:
    if not pin_moved(tree, trial):
        result["flags"].append(f"no shelf pin moved to {trial.candidate.tag} in {trial.consumer.project}/pyproject.toml")
    return not result["flags"] and (reused or any(step["name"] == "apply" for step in result["steps"]))


def finish(tree: Path, trial: Trial, env: dict[str, str], result: ConsumerResult, apply_output: str) -> None:
    if trial.commands.mode == "upgrade":
        return
    if clone_verdict(trial, result, apply_output):
        result["check_source"] = "apply-clean-clone"
        return
    if trial.commands.mode == "preview":
        try:
            step, out = preview(tree, trial, env)
        except (OSError, ValueError) as error:
            result["flags"].append(f"preview could not run: {error}")
            return
        command = "preview"
    else:
        step, out = trial.run("check", trial.commands.check, tree, env)
        command = " ".join(trial.commands.check)
    result["steps"].append(step)
    if step["exit"]:
        result["flags"].append(failure(command, step, out, trial.consumer.project))


def clone_verdict(trial: Trial, result: ConsumerResult, output: str) -> bool:
    return (
        trial.commands.mode == "trial"
        and trial.commands.check == ("just", "check")
        and not result["flags"]
        and result.get("upgrade_ready") is True
        and not (trial.commands.stop and trial.commands.stop.is_set())
        and any(step["name"] == "plan-after" for step in result["steps"])
        and all(
            not step.get("survivors") and (not step["exit"] or (step["name"] == "plan" and step["exit"] in {1, 2}))
            for step in result["steps"]
        )
        and bool(CLONE_PASSED.search(output))
    )


def preview(tree: Path, trial: Trial, env: dict[str, str]) -> tuple[dict[str, object], str]:
    names = replay_steps.preview_steps(tree, trial.consumer.project)
    if not names:
        message = "no non-test gate steps"
        raise ValueError(message)
    with replay_steps.command(tree, names, trial.commands.steps, "preview") as argv:
        return trial.run("preview", argv, tree, {**env, "GATE_SLOTS": "0"})


def failure(command: str, step: dict[str, object], out: str, project: str) -> str:
    names = replay_steps.failed(out, project)
    tests = sorted({test for name in names for test in replay_steps.test_ids(step, name)} or set(replay_steps.TEST_ID.findall(out)))
    if tests:
        detail = f"failing steps: {', '.join(names)}; failing tests: {', '.join(tests)}"
    elif names:
        detail = f"failing steps: {', '.join(names)}"
    else:
        lines = [line for line in out.strip().splitlines() if "audit-only rows failing" not in line]
        detail = lines[-1] if lines else "no failure details"
    if command == "apply" and (applied := applied_detail(out)):
        detail = f"{applied}; {detail}" if names or tests else applied
    return f"{command} exit {step['exit']}: {detail}"


def applied_detail(out: str) -> str:
    summary = replay_steps.APPLIED.search(out)
    if summary is None:
        return ""
    listed = re.findall(r"^apply: failing rows(?: after verification)?: (.+)$", out, re.MULTILINE)
    rows = [row.strip() for line in listed for row in line.split(",") if row.strip() not in {"", "none"}]
    rows.extend(re.findall(r"^    ([a-z][\w-]*(?:\.[\w-]+)+):", out, re.MULTILINE))
    findings = f"; failing rows: {', '.join(dict.fromkeys(rows))}" if rows else ""
    return summary[0] + findings


def pin_moved(tree: Path, trial: Trial) -> bool:
    pyproject = tree / trial.consumer.project / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8") if pyproject.is_file() else ""
    return any(f'tag = "{trial.candidate.tag}"' in line for line in text.splitlines() if "yoselabs/shelf" in line)


def engine_python(tree: Path, project: str) -> dict[str, str]:
    for pinned in (tree / project / ".python-version", tree / ".python-version"):
        if pinned.is_file() and (wanted := pinned.read_text(encoding="utf-8").strip()):
            return {"UV_PYTHON": wanted.splitlines()[0]}
    return {}
