from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["SCHEMA", "outcome", "verdict"]

SCHEMA: Final = 3
_LEGACY = {"pass": "pass", "FAIL": "fail", "fail": "fail", "stop": "unknown"}
_RECEIPT = re.compile(r"(^|: )receipt ")


def outcome(status: str, why: str = "") -> str:
    if status == "skipped":
        return "reused" if _RECEIPT.search(why) else "skipped"
    return _LEGACY.get(status, "unknown")


def verdict(state: str, outcomes: Mapping[str, str]) -> str:
    if state in {"running", "queued"}:
        return "running"
    if "fail" in outcomes.values() or state.startswith("FAIL"):
        return "fail"
    if not outcomes or any(found not in {"pass", "reused"} for found in outcomes.values()):
        return "incomplete"
    return "pass" if state == "ok" else "incomplete"
