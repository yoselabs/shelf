from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import approvals, config, hidden_files
from blueprint.config_at import as_table, read_toml
from blueprint.exemption import Shape
from blueprint.hidden_files import ALLOW_FILE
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
        f"[plugins] {name} = false: use `blueprint exception add approval plugin-off:{name} --file {where} --reason <why>`"
        for name in off
        if (f"plugin-off:{name}", where) not in granted
    ]


def _allow_entries(repo: Path, today: date) -> list[str]:
    allow = as_table(read_toml(repo / ALLOW_FILE).get("allow"))
    obsolete = hidden_files.redundant(repo)
    return [
        f"{ALLOW_FILE} {key!r}: {why}"
        for key, entry in sorted(allow.items())
        if key not in obsolete
        if (why := Shape.ALLOW.parse(entry, subject=key).lacks_yes(today))
    ]


def unsigned(repo: Path, today: date) -> list[str]:
    state = load_state(repo, today)
    out = _exceptions(state, today)
    try:
        out += [f"approval `{a.key[0]}` in {a.key[1]!r}: {why}" for a in approvals.load(repo) if (why := a.problem(today))]
        granted = approvals.granted(repo, today)
        out += _plugins_off(repo, state, granted)
        out += _allow_entries(repo, today)
    except ValueError as exc:
        out.append(f"cannot read the records ({exc})")
    return out
