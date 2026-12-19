"""The gate's default output, small for an agent that pays per token: one summary line when green, the failures when red.

Green: `gate ok: 13 steps (2 skipped), 142s`; a step skipped by a receipt adds `; warm: N by receipt, not a cold baseline`;
a gate that queued behind other sessions' gates ends `142s work, queued 95s`.
Red: per failed step `FAIL NAME (exit N) Ns | log PATH` and its pytest `FAILED ...` ids, then
`gate FAIL: a b (2 of 13 steps), 142s`. A step that did nothing when told to run (WARN) and the steps not judged under --fail-fast get
their own line; nothing else is printed, no header, no per-step line. `$GATE_VERBOSE` set brings the full output back (`gate_runner.steps`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from gate_runner.heartbeat import cut
from gate_runner.recap import FAILED_IDS
from gate_runner.steps import SKIPPED, _label, _status, seconds_line

if TYPE_CHECKING:
    from collections.abc import Mapping

    from gate_runner.steps import Report, Step

__all__ = ["outline"]


def _is_skipped(step: Step) -> bool:
    return step.returncode == 0 and any(line.startswith(SKIPPED) for line in step.log.splitlines())


def _failure(step: Step, labels: Mapping[str, str] | None) -> list[str]:
    where = f"log {step.log_path}" if step.log_path else f"`just {step.name}` prints it again"
    lines = [f"FAIL {_label(labels, step.name)} (exit {step.returncode}) {step.seconds}s | {where}"]  # never cut: the path is the point
    lines += [cut(line) for line in step.log.splitlines() if line.startswith("FAILED ")][:FAILED_IDS]
    return lines


def outline(report: Report, *, why: Mapping[str, str] | None = None, labels: Mapping[str, str] | None = None) -> list[str]:
    """The lines a gate prints in its default, compact form."""
    lines: list[str] = []
    for step in report.failed:
        lines += _failure(step, labels)
    for step in report.steps:
        if not _is_skipped(step) and _status(step, (why or {}).get(step.name, "")) == "WARN":
            lines.append(f"WARN {_label(labels, step.name)} did nothing though told to run")
    if report.not_judged:
        lines.append("not judged (stopped by --fail-fast): " + " ".join(_label(labels, s.name) for s in report.not_judged))
    skipped = sum(_is_skipped(step) for step in report.steps)
    warm = sum(_is_skipped(step) and "receipt" in step.log.splitlines()[0] for step in report.steps)
    note = f"; warm: {warm} by receipt, not a cold baseline" if warm else ""
    count = f"{len(report.steps)} steps" + (f" ({skipped} skipped{note})" if skipped else "")
    if report.failed:
        names = " ".join(_label(labels, step.name) for step in report.failed)
        lines.append(f"gate FAIL: {names} ({len(report.failed)} of {len(report.steps)} steps), {seconds_line(report)}")
    else:
        lines.append(f"gate {'STOPPED' if report.not_judged else 'ok'}: {count}, {seconds_line(report)}")
    return lines
