from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import json_layout
from blueprint.fix import Fix
from blueprint.model import USES_BEADS, FixedBy, check, failing, not_set_up, passing, uses_beads

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_METRICS_ENV = "BD_DISABLE_METRICS"
_SESSION_HOOKS = {
    "SessionStart": ("bd prime", "a SessionStart hook running `bd prime --hook-json`, so every session starts with the backlog"),
    "Stop": ("in_progress", "a Stop hook listing beads left in_progress, so no session ends with work silently open"),
}


def _metrics_text(text: str) -> str:
    data = json.loads(text)
    data.setdefault("env", {})[_METRICS_ENV] = "1"
    return json.dumps(data, indent=json_layout.json_indent(text), ensure_ascii=False) + "\n"


def _hooks_text(text: str) -> str:
    data = json.loads(text)
    hooks = data.setdefault("hooks", {})
    for event, command in (("SessionStart", "bd prime --hook-json"), ("Stop", "bd list --status in_progress")):
        if _SESSION_HOOKS[event][0] not in json.dumps(hooks.get(event, [])):
            hooks.setdefault(event, []).append({"hooks": [{"type": "command", "command": command}]})
    return json.dumps(data, indent=json_layout.json_indent(text), ensure_ascii=False) + "\n"


def _metrics_fix(ctx: Context) -> Fix | None:
    data = _settings(ctx)
    if data is None or not isinstance(data.get("env", {}), dict):
        return None
    path = ".claude/settings.json"
    return Fix(edits={path: _metrics_text}) if ctx.read(path) is not None else Fix(creates={path: _metrics_text("{}")})


def _hooks_fix(ctx: Context) -> Fix | None:
    data = _settings(ctx)
    hooks = data.get("hooks", {}) if data is not None else None
    if not isinstance(hooks, dict) or any(not isinstance(hooks.get(event, []), list) for event in _SESSION_HOOKS):
        return None
    path = ".claude/settings.json"
    return Fix(edits={path: _hooks_text}) if ctx.read(path) is not None else Fix(creates={path: _hooks_text("{}")})


def _settings(ctx: Context) -> dict[str, object] | None:
    raw = ctx.read(".claude/settings.json")
    if raw is None:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


@check(
    "agents.bd-metrics-off",
    f"every agent session runs bd with metrics off ({_METRICS_ENV}=1 in .claude/settings.json)",
    applies=uses_beads,
    applies_when=USES_BEADS,
    layer="agent",
    fix=_metrics_fix,
)
def bd_metrics_off(ctx: Context) -> Finding:
    settings = _settings(ctx)
    if settings is None:
        return failing(".claude/settings.json is not a JSON object", "fix the JSON")
    env = settings.get("env", {})
    if not isinstance(env, dict) or env.get(_METRICS_ENV) != "1":
        return not_set_up(f'{_METRICS_ENV} is not "1" in .claude/settings.json env', f'add "env": {{"{_METRICS_ENV}": "1"}}', FixedBy.AUTO)
    return passing(f"{_METRICS_ENV}=1 in .claude/settings.json")


@check(
    "agents.session-hooks",
    "Claude Code session hooks: SessionStart primes the backlog, Stop flags open work",
    applies=uses_beads,
    applies_when=USES_BEADS,
    layer="agent",
    fix=_hooks_fix,
)
def session_hooks(ctx: Context) -> Finding:
    settings = _settings(ctx)
    if settings is None:
        return failing(".claude/settings.json is not a JSON object", "fix the JSON")
    hooks = json.dumps(settings.get("hooks", {}))
    missing = [why for event, (needle, why) in _SESSION_HOOKS.items() if f'"{event}"' not in hooks or needle not in hooks]
    if missing:
        return not_set_up(f"missing {'; '.join(missing)}", "copy both hooks from the shelf's .claude/settings.json", FixedBy.AUTO)
    return passing("SessionStart runs bd prime; Stop flags in-progress beads")
