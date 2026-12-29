from __future__ import annotations

from any_stt.errors import AnySpeechError

DEFAULT_BUDGET_GB = 8.0


class MemoryBudgetError(AnySpeechError):
    pass


def check_peak(peak_gb: float | None, budget_gb: float) -> None:
    if peak_gb is not None and peak_gb > budget_gb:
        message = f"peak memory {peak_gb:.2f} GB is over the {budget_gb:.2f} GB budget"
        raise MemoryBudgetError(message)
