from __future__ import annotations

from typing import TYPE_CHECKING

from gate_runner.heartbeat import cut
from gate_runner.recap import FAILED_IDS
from gate_runner.step_render import SKIPPED, label, seconds_line, status, unjudged_lines

if TYPE_CHECKING:
    from collections.abc import Mapping

    from gate_runner.steps import Report, Step

__all__ = ["outline"]


def _is_skipped(step: Step) -> bool:
    return step.returncode == 0 and any(line.startswith(SKIPPED) for line in step.log.splitlines())


def _failure(step: Step, labels: Mapping[str, str] | None) -> list[str]:
    where = f"log {step.log_path} | rerun: just {step.name}" if step.log_path else f"`just {step.name}` prints it again"
    lines = [f"FAIL {label(labels, step.name)} (exit {step.returncode}) {step.seconds}s | {where}"]
    lines += [cut(line) for line in step.log.splitlines() if line.startswith("FAILED ")][:FAILED_IDS]
    return lines


def outline(report: Report, *, why: Mapping[str, str] | None = None, labels: Mapping[str, str] | None = None) -> list[str]:
    lines: list[str] = []
    for step in report.failed:
        lines += _failure(step, labels)
    for step in report.steps:
        if not _is_skipped(step) and status(step, (why or {}).get(step.name, "")) == "WARN":
            lines.append(f"WARN {label(labels, step.name)} did nothing though told to run")
    for step in report.not_judged:
        if step.log.startswith("not run "):
            lines.append(step.log.splitlines()[0])
    stopped = [s for s in report.not_judged if not s.log.startswith("not run ")]
    if stopped:
        lines.append("not judged (stopped by --fail-fast): " + " ".join(label(labels, s.name) for s in stopped))
    lines += unjudged_lines(report)
    skipped = sum(_is_skipped(step) for step in report.steps)
    warm = sum(_is_skipped(step) and "receipt" in step.log.splitlines()[0] for step in report.steps)
    note = f"; warm: {warm} by receipt, not a cold baseline" if warm else ""
    count = f"{len(report.steps)} steps" + (f" ({skipped} skipped{note})" if skipped else "")
    if report.failed:
        names = " ".join(label(labels, step.name) for step in report.failed)
        lines.append(f"gate FAIL: {names} ({len(report.failed)} of {len(report.steps)} steps), {seconds_line(report)}")
    else:
        lines.append(f"gate {'STOPPED' if report.not_judged else 'ok'}: {count}, {seconds_line(report)}")
    return lines
