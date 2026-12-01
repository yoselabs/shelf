"""The receipts a finished gate leaves: one per step that passed, judged something and saw its inputs stay put."""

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
    """Leave a receipt for each finished step that passed, judged something, and saw its inputs stay put."""

    def record(report: Report) -> None:
        if receipts is None or before is None or GateState(repo, receipts, env).unjudged_reason() is not None:
            return
        passed = [step.name for step in report.steps if recordable(step)]
        after = inputs.files_of(repo, env) if passed else None  # nothing ran: no second look at the tree
        if after is None:
            return
        stable = inputs.step_keys(repo, passed, before)
        now = inputs.step_keys(repo, passed, after)
        for name, found in stable.items():
            if now.get(name) == found:  # a file edited during the run: the step judged a tree that no longer exists
                try:
                    receipts.record(inputs.receipt_name(name), found)
                except OSError as err:  # a store that cannot be written only costs a rerun
                    tell(f"no receipt left for {name}: {err}")

    return record
