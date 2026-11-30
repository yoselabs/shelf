"""Measured host facts, as data: `supports(surface, capability)` is True, False, or None when never measured."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast


def ledger() -> dict[str, dict[str, Any]]:  # Any: JSON wire shape defined by the MCP Apps spec
    return cast("dict[str, dict[str, Any]]", json.loads((Path(__file__).parent / "ledger.json").read_text()))


def supports(surface: str, capability: str) -> bool | int | None:
    """True/False as measured; a number for a measured limit; None for an unknown surface or capability."""
    return cast("bool | int | None", ledger().get(surface, {}).get("facts", {}).get(capability))
