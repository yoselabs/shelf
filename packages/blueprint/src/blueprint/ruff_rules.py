from __future__ import annotations

import posixpath
import string
from typing import TYPE_CHECKING

from blueprint.model import as_list, toml_table
from blueprint.tools.ruff import FILES, chain, resolve

if TYPE_CHECKING:
    from blueprint.model import Context

_ADDED = ("extend-select", "extend-ignore", "ignore")


def _parsed(ctx: Context, path: str) -> dict[str, object] | None:
    return None if ctx.read(path) is None else ctx.toml(path)


def _resolved(ctx: Context) -> dict[str, object] | None:
    parsed = {name: data for name in FILES if (data := _parsed(ctx, ctx.py(name))) is not None}
    found = resolve(parsed.get)
    return found.settings if found else None


def _lint_chain(ctx: Context) -> list[dict[str, object]]:
    return [t for c in chain(ctx.py_folder(), lambda path: _parsed(ctx, path)) if (t := toml_table(c.settings, "lint"))]


def _lint_table(ctx: Context) -> dict[str, object] | None:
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
    letters = text.rstrip(string.digits)
    return letters, text[len(letters) :]


def _covers(entry: str, code: str) -> bool:
    if entry == "ALL" or (code == "C90" and entry == "C901"):
        return True
    entry_letters, entry_digits = _letters_digits(entry)
    code_letters, code_digits = _letters_digits(code)
    same_linter = entry_letters == code_letters or (entry_letters == "PL" and code_letters in {"PLC", "PLE", "PLR", "PLW"})
    return same_linter and (code_digits.startswith(entry_digits) if entry_letters == code_letters else not entry_digits)


def selects(ctx: Context, code: str) -> bool:
    table = _lint_table(ctx)
    if table is None:
        return False
    chosen = any(_covers(e, code) for e in _names(table, "select", "extend-select"))
    ignored = any(_covers(e, code) for e in _names(table, "ignore", "extend-ignore"))
    return chosen and not ignored


def has_lint_table(ctx: Context) -> bool:
    return _lint_table(ctx) is not None


def excluded(ctx: Context) -> tuple[str, ...]:
    folder = ctx.py_folder()
    patterns = _names(_resolved(ctx) or {}, "exclude", "extend-exclude")
    repo_paths = [posixpath.normpath(posixpath.join(folder, pat)) for pat in patterns]
    return tuple(p for pat in repo_paths for p in (pat, f"{pat.rstrip('/')}/*"))
