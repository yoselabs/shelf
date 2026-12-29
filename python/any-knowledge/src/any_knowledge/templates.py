from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"


def render(name: str) -> str:
    return (TEMPLATES / "agents" / f"{name}.md").read_text()
