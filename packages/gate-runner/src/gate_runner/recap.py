from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from gate_runner.steps import Step

__all__ = ["FAILED_IDS", "recap"]

FAILED_IDS = 20
CUT = 200


def recap(failed: Sequence[Step], labels: Mapping[str, str] | None = None) -> list[str]:
    lines: list[str] = []
    for step in failed:
        shown = (labels or {}).get(step.name, step.name)
        lines.append(f"{shown} log: {step.log_path or f'`just {step.name}` prints it again'}"[:CUT])
        lines += [line[:CUT] for line in step.log.splitlines() if line.startswith("FAILED ")][:FAILED_IDS]
    return lines
