from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import Enum

__all__ = ["RENDERED_HEADER", "Env", "Limits", "Part", "Scope", "Step"]

_RECIPE_NAME = re.compile(r"[A-Za-z_][\w-]*(::[A-Za-z_][\w-]*)*")
_STACK_DIRECTORY = "[working-directory('@PY@')]"
_MB = "max-rss-mb"
RENDERED_HEADER = (
    "# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it\n"
    "# only through a declared override (gate.recipe-shadowing).\n"
)


class Env(Enum):
    ENGINE = "engine"
    STACK = "stack"


class Scope(Enum):
    REPO = "repo"
    FOLDER = "folder"


@dataclass(frozen=True)
class Limits:
    max_rss_mb: int | None = None


@dataclass(frozen=True)
class Step:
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
    file: str
    header: str
    steps: tuple[Step, ...]

    def text(self, *, capper: str = "") -> str:
        recipes = [r for s in self.steps for r in (s.recipe(capper=capper), s.whole.recipe(capper=capper) if s.whole else "") if r]
        return self.header + "\n\n".join(recipes) + "\n"
