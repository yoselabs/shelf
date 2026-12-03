"""The agent-doc templates: docs/agents/ files and the AGENTS.md managed block, rendered by `blueprint gate render` (shelf-m9xf).

This package holds the text; blueprint finds the folder and renders it per repo.
"""

from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"


def render(name: str) -> str:
    """The text of one docs/agents template."""
    return (TEMPLATES / "agents" / f"{name}.md").read_text()
