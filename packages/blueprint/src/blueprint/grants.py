"""Every switch in a repo's config that loosens a gate, and whether it carries the owner's yes (ADR 0042).

An agent can edit any of these files, so none of them may grant by itself: a waiver, a disagreement override, a `[plugins]` switch
turning a concern off, a `[tool.shelf-preset]` self-excuse, a `.config/hidden-files/allow.toml` entry and an `[[approval]]`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import approvals, config, preset
from blueprint.config_at import as_table, read_toml
from blueprint.exemption import Shape
from blueprint.hidden_files import ALLOW_FILE
from blueprint.model import as_strs, toml_table
from blueprint.plugins import load_plugins
from blueprint.profile import STATE_FILE, load_state

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

    from blueprint.profile import State


def _exceptions(state: State, today: date) -> list[str]:
    out = [f"override `{o.id}`{f' ({o.scope})' if o.scope else ''}: {why}" for o in state.overrides if (why := o.record.unconfirmed(today))]
    return out + [f"waiver `{w.id}`: {why}" for w in state.waivers if w.id and (why := w.record.unconfirmed(today))]


def _plugins_off(repo: Path, state: State, granted: dict[tuple[str, str], int]) -> list[str]:
    known = load_plugins()
    where = next(iter(config.state_files(repo)), STATE_FILE)
    off = [name for name, on in state.plugins if not on and known[name].default != "off"]
    return [
        f'[plugins] {name} = false: no [[approval]] rule = "plugin-off:{name}", file = "{where}"'
        for name in off
        if (f"plugin-off:{name}", where) not in granted
    ]


def _preset_excuses(repo: Path, granted: dict[tuple[str, str], int]) -> list[str]:
    manifest = config.manifest(repo)
    if not manifest.is_file() or preset.is_shelf(manifest.parent):
        return []
    file = manifest.relative_to(repo).as_posix()
    declared = toml_table(read_toml(manifest), "tool", "shelf-preset")
    rules = [f"preset:{axis}:{item}" for axis, value in declared.items() for item in as_strs(value) or [str(value)] if value]
    return [f'[tool.shelf-preset]: no [[approval]] rule = "{rule}", file = "{file}"' for rule in rules if (rule, file) not in granted]


def _allow_entries(repo: Path, today: date) -> list[str]:
    allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
    return [
        f"{ALLOW_FILE} {key!r}: {why}"
        for key, entry in sorted(allow.items())
        if (why := Shape.ALLOW.parse(entry, subject=key).lacks_yes(today))
    ]


def unsigned(repo: Path, today: date) -> list[str]:
    """One line per grant that lacks the owner's yes; a file that cannot be read is one too."""
    state = load_state(repo, today)
    out = _exceptions(state, today)
    try:
        out += [f"approval `{a.key[0]}` in {a.key[1]!r}: {why}" for a in approvals.load(repo) if (why := a.problem(today))]
        granted = approvals.granted(repo, today)
        out += _plugins_off(repo, state, granted)
        out += _preset_excuses(repo, granted)
        out += _allow_entries(repo, today)
    except ValueError as exc:
        out.append(f"cannot read the records ({exc})")
    return out
