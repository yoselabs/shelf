"""The one `Step` record: a gate step, whoever contributes it (the engine, a stack, a framework or the consumer's `[[step]]`).

`render` composes a list of these and writes each one's just recipe the same way: a step is its name, what it runs, what it reads, what it
needs first, its limits and the environment it runs in. A step with no `run` is defined elsewhere (a part template or the repo's own
justfile): it still counts for the gate's list, the whole form and the label of the project it judges. Stack-neutral: this module names no
stack, tool or interpreter; the command that starts the engine's own verbs comes in as an argument.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import Enum

__all__ = ["RENDERED_HEADER", "Env", "Limits", "Part", "Scope", "Step"]

_RECIPE_NAME = re.compile(r"[A-Za-z_][\w-]*(::[A-Za-z_][\w-]*)*")
_STACK_DIRECTORY = "[working-directory('@PY@')]"  # the stack folder: `render` fills it in, or drops it for a stack at the repo root
_MB = "max-rss-mb"
RENDERED_HEADER = (
    "# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it\n"
    "# only through a declared override (gate.recipe-shadowing).\n"
)


class Env(Enum):
    """Where a step's command runs: `ENGINE` at the repo root, with the engine's own environment; `STACK` in the stack's folder."""

    ENGINE = "engine"
    STACK = "stack"


class Scope(Enum):
    """What a step's default input globs are relative to: `REPO`, the whole repo; `FOLDER`, the stack's own folder, which it alone reads."""

    REPO = "repo"
    FOLDER = "folder"


@dataclass(frozen=True)
class Limits:
    """What a step may use: the most resident megabytes its process tree may hold (None: no cap)."""

    max_rss_mb: int | None = None


@dataclass(frozen=True)
class Step:
    """One gate step.

    `run`: the recipe body, one line each, in just syntax. `doc`: the comment lines above the recipe. `attrs`: just attributes beyond
    `group('gate')` (`script`). `reads`: the globs of the files that start it; None for a step whose inputs the blueprint ships.
    `needs`: recipes it depends on. `owner`: the project folder it judges, None for the repo. `whole`: the release gate's form of it.
    `quick`: its place among the steps `just preflight` runs, 0 when it is not one. `scope`: what its default input globs start from.
    """

    name: str
    run: tuple[str, ...] = ()
    doc: tuple[str, ...] = ()
    attrs: tuple[str, ...] = ()
    reads: tuple[str, ...] | None = None
    needs: tuple[str, ...] = ()
    limits: Limits = Limits()
    env: Env = Env.ENGINE
    owner: str | None = None
    whole: Step | None = None
    quick: int = 0
    scope: Scope = Scope.REPO

    def recipe(self, *, capper: str = "") -> str:
        """The step's just recipe, or "" when it has no body. `capper` is the command line that runs the cap wrapper (`<engine> capped`)."""
        if not self.run:
            return ""
        head = [*self.doc, *([_STACK_DIRECTORY] if self.env is Env.STACK else []), "[group('gate')]", *(f"[{a}]" for a in self.attrs)]
        needs = "".join(f" {n}" for n in self.needs if _RECIPE_NAME.fullmatch(n))
        return "\n".join([*head, f"{self.name}:{needs}", *(f"    {line}" for line in self._body(capper))])

    def _body(self, capper: str) -> tuple[str, ...]:
        cap = self.limits.max_rss_mb
        if cap is None:
            return self.run
        if len(self.run) != 1 or not capper:
            message = f"{self.name}: a {_MB} cap wraps one command line and needs the command that runs the wrapper"
            raise ValueError(message)
        return (f"{capper} --{_MB} {cap} -- sh -c {shlex.quote(self.run[0])}",)


@dataclass(frozen=True)
class Part:
    """One rendered justfile part: its file under the blueprint folder, its header and the steps whose recipes it holds."""

    file: str
    header: str
    steps: tuple[Step, ...]

    def text(self, *, capper: str = "") -> str:
        """The header, then each step's recipe and its whole form, a blank line apart."""
        recipes = [r for s in self.steps for r in (s.recipe(capper=capper), s.whole.recipe(capper=capper) if s.whole else "") if r]
        return self.header + "\n\n".join(recipes) + "\n"
