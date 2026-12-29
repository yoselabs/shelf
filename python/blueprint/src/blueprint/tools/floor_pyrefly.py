from __future__ import annotations

NAME = "pyrefly"
BASE = "pyrefly.base.toml"
OWN_FILE = "pyrefly.toml"
MANIFEST = "pyproject.toml"
_PYREFLY_FREE = frozenset(
    {
        "extends",
        "search-path",
        "project-includes",
        "python-version",
        "python-platform",
        "python-interpreter-path",
        "python-interpreter",
        "site-package-path",
        "skip-interpreter-query",
        "fallback-python-interpreter-name",
    }
)


def weakens(key: str, value: object) -> str | None:
    if key in _PYREFLY_FREE:
        return None
    if key.startswith("errors."):
        return None if value in {"error", True} else f"is {value!r}: a kind is an error or the floor's own off list"
    if key == "disable-project-excludes-heuristics" and value is True:
        return None
    if key == "use-ignore-files" and value is False:
        return None
    return "can switch off or narrow a check"
