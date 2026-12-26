from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.model_types import Profile

CONFIG = "uv.toml"
LOCK = "uv.lock"
FILES = (CONFIG, LOCK)


ON_PYTHON_UV = "The python-uv stack is detected"


def on_python_uv(profile: Profile) -> bool:
    return "python-uv" in profile.stacks
