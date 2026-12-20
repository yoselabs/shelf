"""An unknown config key: its dotted path and the nearest key blueprint reads at that table."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


@dataclass(frozen=True)
class Unknown:
    """An unknown key's dotted path, with the nearest key blueprint reads at that table (empty when none is close)."""

    path: str
    nearest: str = ""


def nearest(key: str, valid: Iterable[str], prefix: str = "") -> str:
    close = difflib.get_close_matches(key, sorted(valid), n=1)
    return f"{prefix}{close[0]}" if close else ""
