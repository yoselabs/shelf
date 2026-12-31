from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gate_runner import changed
from gate_runner.heartbeat import cut
from gate_runner.recap import recap

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from pathlib import Path

    from gate_runner.step_types import Report, Step

SKIPPED = "skipped "
NOTE = "gate-note: "
SHOWN_HEAD = 10
SHOWN_TAIL = 10
FAILED_LOG_LINES = SHOWN_HEAD + SHOWN_TAIL


def seconds_line(report: Report) -> str:
    return f"{report.total}s work, queued {report.queued}s" if report.queued else f"{report.total}s"


def note(text: str) -> None:
    sys.stdout.write(f"{NOTE}{text}\n")
    sys.stdout.flush()


def _note_of(step: Step) -> str:
    found = [line[len(NOTE) :].strip() for line in step.log.splitlines() if line.startswith(NOTE)]
    return found[-1] if found else ""


def label(labels: Mapping[str, str] | None, name: str) -> str:
    return (labels or {}).get(name, name)


def unjudged_lines(report: Report) -> list[str]:
    return list(
        dict.fromkeys(
            line for step in report.steps for line in step.log.splitlines() if line and not line[0].isspace() and ": not judged" in line
        )
    )


def _skipped(line: str, name: str, labels: Mapping[str, str] | None) -> str:
    shown = label(labels, name)
    if shown == name:
        return line
    rest = line.removeprefix(SKIPPED)
    return f"{SKIPPED}{shown}{rest.removeprefix(name)}" if rest.startswith(f"{name}:") else f"{SKIPPED}{shown}: {rest}"


def failure_lines(step: Step, labels: Mapping[str, str] | None = None) -> list[str]:
    log = [cut(line) for line in step.log.rstrip("\n").splitlines()]
    lines = [f"--- {label(labels, step.name)} ✗ {step.seconds}s"]
    if len(log) <= SHOWN_HEAD + SHOWN_TAIL:
        lines += log
    else:
        hidden = len(log) - SHOWN_HEAD - SHOWN_TAIL
        lines += [*log[:SHOWN_HEAD], f"... {hidden} more lines ...", *log[-SHOWN_TAIL:]]
    lines.append(f"log: {step.log_path}" if step.log_path else f"log: `just {step.name}` prints it again")
    return lines


def _reason(why: str, name: str) -> str:
    return why.removeprefix(f"run {name}: ")


def status(step: Step, why: str) -> str:
    if step.stopped:
        return "stop"
    if step.returncode != 0:
        return "FAIL"
    if why.startswith("run ") and _note_of(step).split(" ", 1)[0] == "0":
        return "WARN"
    return "ok"


def recordable(step: Step) -> bool:
    if step.returncode != 0 or step.stopped or any(line.startswith(SKIPPED) for line in step.log.splitlines()):
        return False
    return _note_of(step).split(" ", 1)[0] != "0"


@dataclass(frozen=True)
class RenderStyle:
    step_budget: float
    gate_budget: float
    shown: Collection[str] = ()
    why: Mapping[str, str] | None = None
    labels: Mapping[str, str] | None = None
    load: str = ""


def render(report: Report, style: RenderStyle) -> list[str]:
    shown, labels, load = style.shown, style.labels, style.load
    why = style.why or {}
    lines: list[str] = []
    counts = {"ok": 0, "skipped": 0, "WARN": 0, "FAIL": 0, "stop": 0}
    for step in report.steps:
        skip = next((line for line in step.log.splitlines() if line.startswith(SKIPPED)), None)
        if skip is not None and step.returncode == 0:
            lines.append(cut(_skipped(skip, step.name, labels)))
            counts["skipped"] += 1
            continue
        verdict = status(step, why.get(step.name, ""))
        counts[verdict] += 1
        over = f" ⚠ over {style.step_budget:g}s" if step.seconds > style.step_budget else ""
        parts = [_reason(why.get(step.name, ""), step.name), _note_of(step)]
        if verdict == "FAIL":
            parts.append(f"log {step.log_path}" if step.log_path else "")
        detail = " | ".join(p for p in parts if p)
        lines.append(cut(f"{verdict:<4} {label(labels, step.name)} {step.seconds}s{over}" + (f" | {detail}" if detail else "")))
    for step in report.failed:
        if step.name not in shown:
            lines += failure_lines(step, labels)
    if report.total > style.gate_budget:
        lines.append(
            f"gate: ⚠ {report.total}s is over the {style.gate_budget:g}s gate budget: "
            f"find the slow step above{f' ({load})' if load else ''}"
        )
    for step in report.not_judged:
        if step.log.startswith("not run "):
            lines.append(step.log.splitlines()[0])
    if any(not step.log.startswith("not run ") for step in report.not_judged):
        lines.append(
            "gate: not judged (stopped by --fail-fast, run without it to see them): "
            + " ".join(label(labels, s.name) for s in report.not_judged if not s.log.startswith("not run "))
        )
    verdict = (
        "FAIL " + " ".join(label(labels, step.name) for step in report.failed)
        if report.failed
        else ("STOPPED" if report.not_judged else "ok")
    )
    return [
        *lines,
        *unjudged_lines(report),
        f"gate {verdict} | {' '.join(f'{n} {k}' for k, n in counts.items() if n)} | {seconds_line(report)}",
        *recap(report.failed, labels),
    ]


def header(repo: Path, names: Sequence[str], why: Mapping[str, str] | None = None, labels: Mapping[str, str] | None = None) -> str:
    if why and all(text.endswith("--all") for text in why.values()):
        return f"gate base=- files=all: {' '.join(label(labels, n) for n in names)}"
    start = changed.base(repo)
    moved = changed.changed_since(repo, start) if start else None
    where = f"base={start[:7]} files={len(moved)}" if start and moved is not None else "base=NONE files=all"
    return f"gate {where}: {' '.join(label(labels, n) for n in names)}"


@dataclass(frozen=True)
class ReportDelivery:
    step_budget: float
    gate_budget: float
    shown: Collection[str]
    why: Mapping[str, str] | None
    labels: Mapping[str, str] | None
    load: Callable[[], str] | None
    outline: Callable[..., list[str]] | None

    def lines(self, report: Report) -> list[str]:
        if self.outline is not None:
            return self.outline(report, why=self.why, labels=self.labels)
        return render(
            report,
            RenderStyle(self.step_budget, self.gate_budget, self.shown, self.why, self.labels, self.load() if self.load else ""),
        )
