from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner.cpu_activity import at_start
from gate_runner.git_env import without_git_location
from gate_runner.notice import announce

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


def child_env(
    env: Mapping[str, str], tty: int, scratch: str, activity: Callable[[Path], float], say: Callable[[str], None]
) -> dict[str, str]:
    sampled = at_start(env, Path(scratch) / "activity", activity, say)
    inherited = {name: value for name, value in without_git_location(sampled).items() if name != "PYTHONPATH"}
    return {**announce(inherited, tty), "GATE_RUN_CACHE": str(Path(scratch) / "plans")}
