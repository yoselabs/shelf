"""Which ruff rules a repo's lint config selects, read from the parsed TOML (a text match let `ignore = ["S"]` pass)."""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from blueprint.model import as_list, toml_table
from blueprint.tools.ruff import FILES, chain, resolve

if TYPE_CHECKING:
    from blueprint.model import Context

# Probed with `ruff check --show-settings` (ruff 0.17): a child's `select` replaces the parent's and drops the parent's `ignore`; its
# `ignore` alone adds to the parent's.
_ADDED = ("extend-select", "extend-ignore", "ignore")  # the parent's and the child's both stay


def _parsed(ctx: Context, path: str) -> dict[str, object] | None:
    """The parsed TOML of a repo-relative path, or None when there is no such file (a file that does not parse reads as empty)."""
    return None if ctx.read(path) is None else ctx.toml(path)


def _resolved(ctx: Context) -> dict[str, object] | None:
    """The ruff settings of the one config ruff reads here (`tools.ruff.resolve`); a file that does not parse is skipped."""
    parsed = {name: data for name in FILES if (data := _parsed(ctx, ctx.py(name))) is not None}
    found = resolve(parsed.get)
    return found.settings if found else None


def _lint_chain(ctx: Context) -> list[dict[str, object]]:
    """The `lint` table of each config in the `extend` chain, base first (a repo that extends a shared base inherits its rules)."""
    return [t for c in chain(ctx.py_folder(), lambda path: _parsed(ctx, path)) if (t := toml_table(c.settings, "lint"))]


def _lint_table(ctx: Context) -> dict[str, object] | None:
    """The merged lint table: `select`/`ignore` of the child-most config that sets them, `extend-*` added across the chain."""
    tables = _lint_chain(ctx)
    merged: dict[str, object] = {}
    for table in tables:
        if "select" in table:
            merged = {k: v for k, v in merged.items() if k.startswith("extend-")} | {"select": table["select"]}
        for key in _ADDED:
            merged[key] = [*as_list(merged.get(key)), *as_list(table.get(key))]
    return merged if tables else None


def _names(table: dict[str, object], *keys: str) -> list[str]:
    return [str(v) for k in keys for v in as_list(table.get(k))]


def _letters_digits(text: str) -> tuple[str, str]:
    """`PLW0603` -> (`PLW`, `0603`): the linter's letters, then the digits."""
    letters = text.rstrip("0123456789")
    return letters, text[len(letters) :]


def _covers(entry: str, code: str) -> bool:
    """Whether an entry covers `code`: the same linter, a digit prefix (`B` covers B023, never `BLE001`; `A` never `ASYNC`)."""
    if entry == "ALL" or (code == "C90" and entry == "C901"):
        return True
    entry_letters, entry_digits = _letters_digits(entry)
    code_letters, code_digits = _letters_digits(code)
    same_linter = entry_letters == code_letters or (entry_letters == "PL" and code_letters in {"PLC", "PLE", "PLR", "PLW"})
    return same_linter and (code_digits.startswith(entry_digits) if entry_letters == code_letters else not entry_digits)


def selects(ctx: Context, code: str) -> bool:
    """Whether the lint config selects the rule family `code` (`S`, `C90`) and does not ignore it."""
    table = _lint_table(ctx)
    if table is None:
        return False
    chosen = any(_covers(e, code) for e in _names(table, "select", "extend-select"))
    ignored = any(_covers(e, code) for e in _names(table, "ignore", "extend-ignore"))
    return chosen and not ignored


def has_lint_table(ctx: Context) -> bool:
    """Whether the repo has a ruff lint config at all (a repo without one has no rule to keep)."""
    return _lint_table(ctx) is not None


def excluded(ctx: Context) -> tuple[str, ...]:
    """The repo paths ruff skips: `exclude` and `extend-exclude` of the config ruff reads.

    Ruff reads a pattern from the folder of its config, so in `backend/` the pattern `../frontend` is the repo's `frontend` (ADR 0034).
    """
    folder = ctx.py_folder()
    patterns = _names(_resolved(ctx) or {}, "exclude", "extend-exclude")
    repo_paths = [posixpath.normpath(posixpath.join(folder, pat)) for pat in patterns]
    return tuple(p for pat in repo_paths for p in (pat, f"{pat.rstrip('/')}/*"))
