from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["FAILED_IDS", "recap"]

FAILED_IDS = 20
CUT = 200


class _Failed(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def log(self) -> str: ...
    @property
    def log_path(self) -> str: ...


def recap(failed: Sequence[_Failed], labels: Mapping[str, str] | None = None) -> list[str]:
    lines: list[str] = []
    for step in failed:
        shown = (labels or {}).get(step.name, step.name)
        lines.append(f"{shown} log: {step.log_path or f'`just {step.name}` prints it again'}"[:CUT])
        lines += [line[:CUT] for line in step.log.splitlines() if line.startswith("FAILED ")][:FAILED_IDS]
    return lines
