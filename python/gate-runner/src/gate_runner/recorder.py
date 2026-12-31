from __future__ import annotations

from typing import TYPE_CHECKING

from gate_runner import inputs
from gate_runner.state import GateState
from gate_runner.steps import recordable

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from gate_runner.receipts import Receipts
    from gate_runner.steps import Report

__all__ = ["recorder"]


def recorder(
    repo: Path, receipts: Receipts | None, before: dict[str, str] | None, env: Mapping[str, str], tell: Callable[[str], None]
) -> Callable[[Report], None]:
    stable = inputs.step_keys(repo, tuple(inputs.declared(repo)), before, env) if before is not None and receipts is not None else {}

    def record(report: Report) -> None:
        if receipts is None or before is None:
            return
        _discard_unjudged(report, stable, receipts)
        if GateState(repo, receipts, env).unjudged_reason() is not None:
            for found in stable.values():
                receipts.discard(found)
            return
        passed = [step.name for step in report.steps if recordable(step)]
        after = inputs.files_of(repo, env) if passed else None
        if after is None:
            return
        now = inputs.step_keys(repo, passed, after, env)
        for name, found in stable.items():
            if now.get(name) == found:
                try:
                    receipts.record(inputs.receipt_name(name), found)
                except OSError as err:
                    tell(f"no receipt left for {name}: {err}")

    return record


def _discard_unjudged(report: Report, stable: Mapping[str, str], receipts: Receipts) -> None:
    for step in report.not_judged:
        if found := stable.get(step.name):
            receipts.discard(found)
