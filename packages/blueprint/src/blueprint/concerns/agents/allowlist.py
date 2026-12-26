from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import readonly_allowlist, tool_manifest
from blueprint.concerns.agents.settings_json import SETTINGS, merge
from blueprint.fix import Fix
from blueprint.model import FixedBy, check, failing, not_applicable, not_set_up, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_PERMS_SHAPE = "a JSON object with list `permissions.allow`"


def _loaded(ctx: Context) -> dict[str, object] | None:
    raw = ctx.read(SETTINGS)
    if raw is None:
        return {}
    data = json.loads(raw)
    perms = data.get("permissions", {}) if isinstance(data, dict) else None
    if not isinstance(data, dict) or not isinstance(perms, dict):
        return None
    if not isinstance(perms.get("allow", []), list):
        return None
    return dict(data)


def wanted(ctx: Context) -> bool:
    return ctx.read(SETTINGS) is not None or bool(ctx.settings.allow)


def missing(ctx: Context) -> list[str] | None:
    data = _loaded(ctx)
    if data is None:
        return None
    perms = data.get("permissions", {})
    have = perms.get("allow", []) if isinstance(perms, dict) else []
    return [rule for rule in readonly_allowlist.render_allow(ctx.profile.stacks, ctx.settings.allow) if rule not in have]


def widened(ctx: Context) -> list[str]:
    data = _loaded(ctx) or {}
    perms = data.get("permissions", {})
    have = perms.get("allow", []) if isinstance(perms, dict) else []
    return [str(rule) for rule in have if tool_manifest.widened(str(rule))]


def _render_allowlist(ctx: Context) -> Fix | None:
    lacking = missing(ctx)
    if not lacking:
        return None
    if not (ctx.repo / SETTINGS).is_file():
        return Fix(creates={SETTINGS: merge("{}\n", lacking)})
    return Fix(edits={SETTINGS: lambda text: merge(text, lacking)})


@check(
    "agents.read-only-allowlist",
    "agent settings carry the permissions computed from the tool manifest (the read rules allowed)",
    layer="agent",
    fix=_render_allowlist,
)
def read_only_allowlist(ctx: Context) -> Finding:
    if not wanted(ctx):
        return not_applicable("no .claude/settings.json and no `[settings] allow`")
    try:
        lacking = missing(ctx)
    except ValueError as exc:
        return failing(f"{SETTINGS} is not valid JSON: {exc}", "fix the JSON by hand", FixedBy.OWNER)
    if lacking is None:
        return failing(f"{SETTINGS} is not {_PERMS_SHAPE}", "fix the JSON by hand", FixedBy.OWNER)
    wide = widened(ctx)
    if wide:
        return failing(
            f"{SETTINGS} `permissions.allow` carries rule(s) the tool manifest classes above read: {', '.join(wide)}",
            "remove them from `permissions.allow`: a write, network or destructive call asks, never auto-allowed",
            FixedBy.OWNER,
        )
    if lacking:
        return not_set_up(
            f"{SETTINGS} lacks {len(lacking)} computed allow rule(s): {', '.join(lacking)}",
            f"append them to `permissions.allow` in {SETTINGS} (apply does; other rules stay)",
            FixedBy.AUTO,
        )
    return passing("`permissions` carries the rules computed from the tool manifest and the repo's additions")
