from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, NamedTuple, TextIO

from gate_runner import inputs, tag_push
from gate_runner.state import GateState

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from gate_runner.receipts import Receipts

__all__ = ["PrePush", "run_pre_push"]


class PrePush(NamedTuple):
    repo: Path
    receipts: Receipts | None
    gate: str
    cmd: Sequence[str]
    runner: str
    env: Mapping[str, str]
    say: Callable[[str], None]


def _exec(push: PrePush, cmd: Sequence[str]) -> int:
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        os.execvpe(cmd[0], list(cmd), dict(push.env))  # noqa: S606
    except OSError as err:
        push.say(f"cannot run {cmd[0]}: {err}")
        return 127


def run_pre_push(push: PrePush, stdin: TextIO) -> int:
    if tags := tag_push.pushed_tags("" if stdin.isatty() else stdin.read(), push.env):
        return tag_push.check_pushed_tags(push.repo, tags)
    cmd = push.cmd[1:] if push.cmd[:1] == ["--"] else push.cmd
    if not cmd:
        push.say("pre-push: give the command after --")
        return 2
    if push.receipts is not None and GateState(push.repo, push.receipts, push.env).green(push.gate):
        always = inputs.always_steps(push.repo)
        if always:
            push.say(f"tree already passed `{push.gate}`; still running {', '.join(always)} (they read more than the tree)")
            steps = [sys.executable, "-m", "gate_runner", "steps", "--all", "--repo", str(push.repo), "--runner", push.runner, *always]
            return _exec(push, steps)
        push.say(f"tree already passed `{push.gate}`; not run again")
        return 0
    return _exec(push, cmd)
