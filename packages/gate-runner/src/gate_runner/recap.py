"""The closing lines of a red gate: for each failed step the log of THIS run and its failing test ids (shelf-8kfl)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from gate_runner.steps import Step

__all__ = ["FAILED_IDS", "recap"]

FAILED_IDS = 20  # failing test ids (pytest short summary `FAILED ...` lines) listed per failed step
CUT = 200


def recap(failed: Sequence[Step], labels: Mapping[str, str] | None = None) -> list[str]:
    """Per failed step: `NAME log: PATH`, then its pytest `FAILED ...` lines; last in the output so a reader of the tail has them."""
    lines: list[str] = []
    for step in failed:
        shown = (labels or {}).get(step.name, step.name)
        lines.append(f"{shown} log: {step.log_path or f'`just {step.name}` prints it again'}"[:CUT])
        lines += [line[:CUT] for line in step.log.splitlines() if line.startswith("FAILED ")][:FAILED_IDS]
    return lines
