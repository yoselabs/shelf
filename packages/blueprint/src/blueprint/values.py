from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import config
from blueprint.agents_block import FILE, region

if TYPE_CHECKING:
    from pathlib import Path

BEGIN, END = "<!-- blueprint:values:begin -->", "<!-- blueprint:values:end -->"
_NOTE = "<!-- rendered by `blueprint gate render` from the repo's blueprint.toml: never edit between the markers -->"
_RULE = "Judge every task, plan, change and review by these. If two clash, the lower number loses. A review tags a finding with the mark."
_OWN = ("nothing", "any change: this list and the values judge the agent's work, so the owner edits them")


def patterns(state: config.StateConfig, name: str | None) -> list[str]:
    return [*(p.path for p in state.protected if p.path), *([name] if state.protected and name else [])]


def protected_paths(repo: Path) -> list[str]:
    state, _, name = config.state(repo)
    return patterns(state, name)


def render(repo: Path) -> str | None:
    state, _, name = config.state(repo)
    if not state.values and not state.protected:
        return None
    parts = [BEGIN, _NOTE]
    if state.values:
        ranked = (" ".join(w for w in (f"{n}.", v.tag, f"**{v.name}.**", v.text) if w) for n, v in enumerate(state.values, 1))
        parts += ["## Values", _RULE, "\n".join(ranked)]
    if state.protected:
        rows = [(f"`{p.path}`", p.may, p.stop) for p in state.protected] + [(f"`{name or config.STATE_FILE}`", *_OWN)]
        table = ["| file | agent MAY update | agent MUST stop for the owner |", "|---|---|---|"]
        table += [f"| {' | '.join(row)} |" for row in rows]
        parts += ["## Protected files", "These files judge the work. An agent never edits what judges its own work.", "\n".join(table)]
    return "\n\n".join([*parts, END])


def drift(repo: Path) -> list[str]:
    rendered = render(repo)
    if rendered is None:
        return []
    path = repo / FILE
    current = region(path.read_text(encoding="utf-8"), BEGIN, END) if path.is_file() else None
    if current is None:
        return [f"{FILE}: no values and protected-files region ({BEGIN} ... {END}); `blueprint gate render` writes it"]
    if current == rendered:
        return []
    return [f"{FILE}: the values region differs from what the blueprint renders (never edit between the markers)"]


def write(repo: Path) -> list[str]:
    if (rendered := render(repo)) is None:
        return []
    path = repo / FILE
    text = path.read_text(encoding="utf-8") if path.is_file() else "# AGENTS.md\n"
    current = region(text, BEGIN, END)
    updated = text.replace(current, rendered, 1) if current is not None else text.rstrip("\n") + "\n\n" + rendered + "\n"
    if updated == text:
        return []
    path.write_text(updated, encoding="utf-8")
    return [f"{FILE} (values region)"]
