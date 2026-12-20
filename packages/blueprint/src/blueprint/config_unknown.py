"""An unknown config key: its dotted path and the nearest key blueprint reads at that table."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import template

if TYPE_CHECKING:
    from collections.abc import Iterable

_SLOT = re.compile(r"\{\{([a-z_]+)\}\}")
UNKNOWN = "is not in blueprint's schema (renamed, removed, mistyped, or newer than this blueprint): fix or delete it"


@dataclass(frozen=True)
class Unknown:
    """An unknown key's dotted path, with the nearest key blueprint reads at that table (empty when none is close)."""

    path: str
    nearest: str = ""


def nearest(key: str, valid: Iterable[str], prefix: str = "") -> str:
    close = difflib.get_close_matches(key, sorted(valid), n=1)
    return f"{prefix}{close[0]}" if close else ""


def line(file: str | None, key: Unknown) -> str:
    """The audit line for one unknown key: where it is, why it fails, and the nearest valid key when one is close."""
    return f"{file}: `{key.path}` {UNKNOWN}" + (f" (nearest valid key: `{key.nearest}`)" if key.nearest else "")


def unused_agent_keys(agents: Iterable[str], slots: set[str]) -> list[Unknown]:
    """The `[agents]` keys no installed template names as a `{{slot}}`, each with the nearest slot."""
    return [Unknown(f"agents.{k}", nearest(k, slots, "agents.")) for k in agents if k not in slots]


def installed_slots() -> set[str] | None:
    """Every `{{name}}` of the installed agent-doc templates; None when they are not installed."""
    folder = template.templates_dir()
    if folder is None:
        return None
    return {m for p in sorted(folder.rglob("*.md")) for m in _SLOT.findall(p.read_text(encoding="utf-8"))} - {"stack_rows", "dev_line"}
