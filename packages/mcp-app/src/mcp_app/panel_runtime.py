"""The panel runtime (panel.js, no dependencies) as text to inline into a resource."""

from __future__ import annotations

from pathlib import Path


def panel_runtime() -> str:
    return (Path(__file__).parent / "panel.js").read_text()
