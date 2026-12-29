from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.gate_step import Env, Limits, Step

__all__ = ["Step", "gate_steps"]

if TYPE_CHECKING:
    from blueprint.config_table import Table


def gate_steps(t: Table) -> tuple[Step, ...]:
    return tuple(_step(d) for d in t.tables("step"))


def _step(t: Table) -> Step:
    env = Env.STACK if t.text("env") == Env.STACK.value else Env.ENGINE
    return Step(
        t.text("name"), (t.text("command"),), reads=t.texts("reads"), needs=t.texts("needs"), limits=Limits(t.count("max-rss-mb")), env=env
    )
