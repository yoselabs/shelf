from __future__ import annotations

import shlex
from typing import Protocol

CONFIG = "uv.toml"
LOCK = "uv.lock"
FILES = (CONFIG, LOCK)
ADD = ("uv", "add")
LOCK_COMMAND = ("uv", "lock")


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


def project_gate_rule(rule: str, folder: str) -> str:
    return rule.replace("uv run just", f"uv run --project {shlex.quote(folder)} just") if folder != "." else rule
