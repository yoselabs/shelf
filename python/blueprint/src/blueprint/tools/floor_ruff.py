from __future__ import annotations

from blueprint.model_walk import toml_table

NAME = "ruff"
CONFIG = "ruff.toml"
STACK = "python"
BASE = "ruff.base.toml"
_LIMITS = {
    "lint.mccabe.max-complexity": 10,
    "lint.pylint.max-args": 5,
    "lint.pylint.max-positional-args": 5,
    "lint.pylint.max-returns": 6,
    "lint.pylint.max-branches": 12,
    "lint.pylint.max-statements": 50,
    "lint.pylint.max-nested-blocks": 5,
    "lint.pylint.max-locals": 15,
    "lint.pylint.max-public-methods": 20,
    "lint.pylint.max-bool-expr": 5,
    "line-length": 140,
}
_RUFF_FREE = frozenset({"extend", "cache-dir", "output-format", "target-version", "src", "lint.extend-select"})
_RUFF_FREE_UNDER = ("format.", "lint.isort.")
_RUFF_REFUSED = frozenset({"format.exclude"})
BANNED_API = "lint.flake8-tidy-imports.banned-api"


def weakens(key: str, value: object) -> str | None:
    if key in _RUFF_FREE or (key.startswith(_RUFF_FREE_UNDER) and key not in _RUFF_REFUSED):
        return None
    if key in _LIMITS:
        limit = _LIMITS[key]
        return None if isinstance(value, int) and value <= limit else f"is above the floor's {limit}"
    if key.startswith(f"{BANNED_API}."):
        named = str(toml_table(value).get("msg", "")).strip()
        return None if named else "needs a `msg` naming what to use instead"
    return "can switch off or narrow a rule"
