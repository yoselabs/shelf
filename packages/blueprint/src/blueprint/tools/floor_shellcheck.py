from __future__ import annotations

import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

NAME = "shellcheck"
CONFIGS = (".shellcheckrc", "shellcheckrc")


def weaknesses(text: str) -> Iterator[tuple[str, str]]:
    for line in text.splitlines():
        for setting in shlex.split(line, comments=True):
            key, _, value = setting.partition("=")
            if key in {"disable", "enable"} or (key, value) in {("severity", "style"), ("external-sources", "true")}:
                continue
            yield key, "can switch off, narrow or redirect a check"
