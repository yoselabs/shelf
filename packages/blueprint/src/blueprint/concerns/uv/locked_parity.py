"""The repo's locked version of each tool blueprint advertises is no lower than the advertised one (`tool_versions.toml`).

The advertised versions are the shelf's own lock, exported at release; a repo may be ahead, never behind: an older ruff misses rules,
fixes and diagnostics the standard was written for.
The remedy is the exact `uv add --dev <tool>==X`; a deviation is a scoped override (`scope` = the tool name) with an expiry or an ADR.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import Sub, check_each, failing, not_applicable, passing
from blueprint.names import canonical_name
from blueprint.tools import uv as uv_files

if TYPE_CHECKING:
    from blueprint.model import Context, Profile

_ID = "stack.python-uv.locked-parity"
_STATEMENT = "the repo locks each tool that blueprint advertises at no lower a version"
_ADVERTISED = Path(__file__).resolve().parent.parent.parent / "tool_versions.toml"


def _advertised() -> dict[str, str]:
    rows = tomllib.loads(_ADVERTISED.read_text(encoding="utf-8")).get("tool", [])
    return {canonical_name(str(r["name"])): str(r["version"]) for r in rows}


def _version_key(version: str) -> tuple[int, ...]:
    """The numeric release segments (`0.17.10` -> (0, 17, 10)); a suffix such as `rc1` or `.post2` is ignored."""
    head = re.match(r"[\d.]*", version)
    return tuple(int(part) for part in (head.group(0) if head else "").split(".") if part)


def _for_locked_parity(profile: Profile) -> bool:
    return "python-uv" in profile.stacks


def _lock_versions(ctx: Context) -> dict[str, str]:
    raw = ctx.toml(ctx.py(uv_files.LOCK)).get("package")
    packages = raw if isinstance(raw, list) else []
    return {canonical_name(str(p["name"])): str(p["version"]) for p in packages if isinstance(p, dict) and "name" in p and "version" in p}


@check_each(_ID, _STATEMENT, applies=_for_locked_parity, layer="stack")
def locked_parity(ctx: Context) -> list[Sub]:
    """Compare each advertised tool the lock holds with its advertised version."""
    locked = _lock_versions(ctx)
    held = {name: version for name, version in _advertised().items() if name in locked}
    if not held:
        return [Sub("stack/python-uv", _ID, _STATEMENT, not_applicable("uv.lock locks none of the advertised tools"))]
    differs = {name: (locked[name], want) for name, want in held.items() if _version_key(locked[name]) < _version_key(want)}
    excused = {name for name in differs if ctx.excused(_ID, name) is not None}
    off = {name: pair for name, pair in differs.items() if name not in excused}
    if not off:
        note = f"; excused: {', '.join(sorted(excused))}" if excused else ""
        return [Sub("stack/python-uv", _ID, _STATEMENT, passing(f"{len(held)} locked tools are at or above the advertised versions{note}"))]
    seen = ", ".join(f"{name} {have} (advertised {want})" for name, (have, want) in sorted(off.items()))
    fix = "; ".join(f"uv add --dev {name}=={want}" for name, (_, want) in sorted(off.items()))
    hint = f' or record a deviation: [[override]] id = "{_ID}", scope = "<tool>", reason, expires = {ctx.expiry_hint()}'
    return [Sub("stack/python-uv", _ID, _STATEMENT, failing(f"locked below advertised: {seen}", fix + hint))]
