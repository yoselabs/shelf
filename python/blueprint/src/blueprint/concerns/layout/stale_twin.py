from __future__ import annotations

from blueprint import parts_folder
from blueprint.model import Context, Finding, FixedBy, check, failing, passing

_ID = "layout.no-stale-twin"
_STATEMENT = "no file sits at an old place while the same file exists at its new place (ADR 0035)"

MOVED: dict[str, str] = {
    parts_folder.LEGACY: parts_folder.FOLDER,
    ".mise": ".config/mise",
}


def _twins(ctx: Context, old: str, new: str) -> list[str]:
    base = ctx.path(old)
    if not base.is_dir():
        return []
    files = (p.relative_to(base).as_posix() for p in sorted(base.rglob("*")) if p.is_file())
    return sorted(f"{old}/{rel}" for rel in files if ctx.path(f"{new}/{rel}").is_file())


def judge(ctx: Context) -> Finding:
    found = [(path, new) for old, new in MOVED.items() for path in _twins(ctx, old, new)]
    if not found:
        return passing("no file is left behind at an old place")
    evidence = ", ".join(f"{path} (also in {new}/)" for path, new in found)
    paths = " ".join(path for path, _ in found)
    remedy = f"`git rm` the old copy of each: {paths} (keep the one at the new place; compare first if they differ)"
    return failing(evidence, remedy, FixedBy.OWNER)


check(_ID, _STATEMENT, layer="stack")(judge)
