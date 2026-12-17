"""Which ruff rules a repo's lint config selects, read from the parsed TOML (a text match let `ignore = ["S"]` pass)."""

from __future__ import annotations

import posixpath
import tomllib
from typing import TYPE_CHECKING

from blueprint.model import as_list, toml_table

if TYPE_CHECKING:
    from blueprint.model import Context

# ruff's own precedence: the first of these that holds a lint table is the config.
_FILES = (".ruff.toml", "ruff.toml", "pyproject.toml")


def _lint_table(ctx: Context) -> dict[str, object] | None:
    for rel in _FILES:
        text = ctx.read(ctx.py(rel))
        if text is None:
            continue
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            continue
        lint = toml_table(data, "tool", "ruff", "lint") if rel == "pyproject.toml" else toml_table(data, "lint")
        if lint:
            return lint
    return None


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
    """The repo paths ruff skips: `exclude` and `extend-exclude` of the first config that sets either.

    Ruff reads a pattern from the folder of its config, so in `backend/` the pattern `../frontend` is the repo's `frontend` (ADR 0034).
    """
    folder = ctx.py_folder()
    for rel in _FILES:
        text = ctx.read(ctx.py(rel))
        if text is None:
            continue
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            continue
        ruff = data.get("tool", {}).get("ruff", {}) if rel == "pyproject.toml" else data
        patterns: list[str] = _names(ruff, "exclude", "extend-exclude") if isinstance(ruff, dict) else []
        if patterns:
            repo_paths = [posixpath.normpath(posixpath.join(folder, pat)) for pat in patterns]
            return tuple(p for pat in repo_paths for p in (pat, f"{pat.rstrip('/')}/*"))
    return ()
