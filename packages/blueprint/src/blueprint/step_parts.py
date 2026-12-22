"""The justfile parts that hold the recipes of the generated and the declared steps (`blueprint gate render`)."""

from __future__ import annotations

from blueprint.gate_step import Env, Part, Step

_GENERATED_HEADER = (
    "# A recipe of the same name in the repo's justfile replaces these only through a declared override (gate.recipe-shadowing).\n"
    "# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.\n\n"
)
_DECLARED_HEADER = (
    "# A recipe of the same name in the repo's justfile replaces these only through a declared override (gate.recipe-shadowing).\n"
    "# Declared steps: each `[[tool.blueprint.gate.step]]` entry is one step, run in parallel with the standard ones.\n\n"
)
_DECLARED_STACK_HEADER = (
    "# A recipe of the same name in the repo's justfile replaces these only through a declared override (gate.recipe-shadowing).\n"
    '# Declared steps that run in the stack\'s folder: each `[[tool.blueprint.gate.step]]` entry with `env = "stack"`.\n\n'
)


def generated(steps: tuple[Step, ...]) -> list[Part]:
    """The `generated.just` part of the `[[tool.blueprint.gate.generated]]` steps, none when there are none."""
    return [Part("generated.just", _GENERATED_HEADER, steps)] if steps else []


def declared(steps: tuple[Step, ...]) -> list[Part]:
    """The parts of the consumer's declared steps: those that run in the engine's environment and those that run in the stack's folder."""
    return [
        Part(file, header, group)
        for file, header, env in (("steps.just", _DECLARED_HEADER, Env.ENGINE), ("steps-stack.just", _DECLARED_STACK_HEADER, Env.STACK))
        if (group := tuple(s for s in steps if s.env is env))
    ]
