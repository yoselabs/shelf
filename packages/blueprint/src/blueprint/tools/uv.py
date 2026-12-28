from __future__ import annotations

from typing import Protocol

CONFIG = "uv.toml"
LOCK = "uv.lock"
FILES = (CONFIG, LOCK)


ON_PYTHON_UV = "The python-uv stack is detected"


class _Detected(Protocol):
    @property
    def stacks(self) -> tuple[str, ...]: ...


def on_python_uv(profile: _Detected) -> bool:
    return "python-uv" in profile.stacks


LANGUAGE = "python"
PROJECT = "pyproject.toml"
TABLE = "uv"
SOURCE_PREFIX = "tool.uv.sources."
MEMBER_ROOTS = frozenset({"packages", "python"})
