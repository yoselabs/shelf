from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


def notice_reused(plan: list[tuple[str, str]], todo: list[tuple[str, str]], env: Mapping[str, str], notice: Callable[[str], None]) -> None:
    if chain := env.get("BLUEPRINT_RELEASE_CHAIN"):
        for path, key in plan:
            if (path, key) not in todo:
                notice(f"reused {path}: same planner key passed in release chain {chain}")


def forget_retry(env: Mapping[str, str]) -> None:
    if retry := env.get("BLUEPRINT_RELEASE_RETRY"):
        Path(retry).unlink(missing_ok=True)
