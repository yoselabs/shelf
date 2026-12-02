"""A program as data: a generator yields typed effects; its declared yield type is its effect row.

``Program[Read | Run, int]`` may yield only ``Read`` and ``Run``; the type checker rejects any other effect. The one
program runs under :func:`run` (real files, locks and processes), :func:`explore` (every outcome of every effect, an
invariant per path) and :func:`simulate` (seeded interleavings on a virtual clock).
"""

from any_plan.effects import (
    Acquire,
    Eff,
    Effect,
    EffectFailedError,
    PlanError,
    Program,
    Read,
    Release,
    Run,
    Sleep,
    Unlink,
    Write,
    do,
    locked,
    mutates,
)
from any_plan.model import (
    DEFAULT_OUTCOMES,
    FAIL,
    ExplosionError,
    Fail,
    Outcome,
    Violation,
    balanced_locks,
    explore,
    locked_effects,
    violations,
)
from any_plan.real import run
from any_plan.sim import SimLoop, SimResult, World, simulate

__all__ = [
    "DEFAULT_OUTCOMES",
    "FAIL",
    "Acquire",
    "Eff",
    "Effect",
    "EffectFailedError",
    "ExplosionError",
    "Fail",
    "Outcome",
    "PlanError",
    "Program",
    "Read",
    "Release",
    "Run",
    "SimLoop",
    "SimResult",
    "Sleep",
    "Unlink",
    "Violation",
    "World",
    "Write",
    "balanced_locks",
    "do",
    "explore",
    "locked",
    "locked_effects",
    "mutates",
    "run",
    "simulate",
    "violations",
]
