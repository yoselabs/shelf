from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import approvals, escape_ledger, escape_scan, gate_graph
from blueprint.concerns.gate import gate_unreadable
from blueprint.fix import Fix
from blueprint.model import Context, Finding, Profile, failing, not_applicable, not_checked, passing

if TYPE_CHECKING:
    from collections.abc import Iterable

    from blueprint.escape_scan import Key

_INTERPOLATION = re.compile(r"\{\{[^}]*\}\}")
_PLACEHOLDER = "placeholder"
_SHELLS = frozenset({"bash", "sh", "dash", "ksh"})
_IGNORED = "SC2050,SC2043"
_FINDING = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: \w+: .*\[(?P<code>SC\d+)\]$")
RECORD = ".config/recipe-shellcheck.json"


@dataclass(frozen=True)
class Hit:
    recipe: str
    line: int
    code: str
    linewise: bool

    def __str__(self) -> str:
        return f"{self.recipe}:{self.line} {self.code}"


def _shell_body(recipe: gate_graph.Recipe) -> str | None:
    script = recipe.script
    first = recipe.body.lstrip().split("\n", 1)[0]
    if recipe.is_shebang:
        if not gate_graph.SHELL_SHEBANG.match(first):
            return None
        text = recipe.body
    elif script is False:
        if Path(recipe.interpreter).name not in _SHELLS:
            return None
        text = recipe.body
    else:
        command = str(script.get("command")) if isinstance(script, dict) else "bash"
        if Path(command).name not in _SHELLS:
            return None
        text = f"#!/usr/bin/env {command}\n{recipe.body}"
    return _INTERPOLATION.sub(_PLACEHOLDER, text)


def _bodies(gate: gate_graph.Gate) -> dict[tuple[str, int, bool], str]:
    bodies = {}
    for name, recipe in sorted(gate.recipes.items()):
        body = _shell_body(recipe)
        if body is None:
            continue
        if not recipe.linewise:
            bodies[name, 0, False] = body
            continue
        pending, start = "", 1
        for line, text in enumerate(body.splitlines(), 1):
            if not pending:
                start = line
            pending += text if pending else text.lstrip("@-")
            if pending.endswith("\\"):
                pending = pending[:-1] + " "
                continue
            if pending.strip():
                bodies[name, start - 2, True] = f"#!/usr/bin/env {Path(recipe.interpreter).name}\n{pending}"
            pending = ""
    return bodies


def _findings(ctx: Context, bodies: dict[tuple[str, int, bool], str]) -> list[Hit] | None:
    with tempfile.TemporaryDirectory(prefix="blueprint-recipes-") as tmp:
        files = {}
        for index, (name, body) in enumerate(bodies.items()):
            path = Path(tmp) / f"{index}.sh"
            path.write_text(body + "\n", encoding="utf-8")
            files[str(path)] = name
        rc = ctx.path(".shellcheckrc")
        done = ctx.run_fresh("shellcheck", "-f", "gcc", "-e", _IGNORED, *(["--rcfile", str(rc)] if rc.is_file() else []), *files)
    if done is None or done.returncode not in {0, 1}:
        return None
    matches = (_FINDING.match(line) for line in done.stdout.splitlines())
    return [
        Hit(files[m["file"]][0], int(m["line"]) + files[m["file"]][1], m["code"], files[m["file"]][2])
        for m in matches
        if m and m["file"] in files
    ]


def measure(ctx: Context) -> list[Hit] | None:
    gate = gate_graph.load(ctx)
    if gate is None:
        return []
    if gate.unread or ctx.env.get("SHELLCHECK_OPTS", "").strip():
        return None
    bodies = _bodies(gate)
    return _findings(ctx, bodies) if bodies and ctx.has("shellcheck") else ([] if not bodies else None)


def _counts(hits: list[Hit], path: str) -> Counter[Key]:
    return Counter((f"recipe-shellcheck:{hit.code}", path) for hit in hits if hit.linewise)


def _historical(ctx: Context, commit: str) -> Counter[Key]:
    paths = [
        name
        for name in escape_scan.filled_paths_at(ctx.repo, commit)
        if Path(name).name in {*gate_graph.JUSTFILES, ".shellcheckrc"} or name.endswith(".just")
    ]
    with tempfile.TemporaryDirectory(prefix="blueprint-recipe-floor-") as tmp:
        root = Path(tmp)
        for name, data in escape_scan.blobs(ctx.repo, commit, paths):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        old = Context(root, Profile("library", (), (), (), None), env=ctx.env)
        gate = gate_graph.load(old)
        hits = measure(old)
        if hits is None:
            message = "historical recipe bodies could not be shellchecked"
            raise ValueError(message)
        return _counts(hits, gate.path) if gate is not None else Counter()


def _ledger(ctx: Context, counts: Counter[Key]) -> escape_ledger.Ledger:
    def at_commit(_repo: Path, commit: str, _paths: Iterable[str]) -> Counter[Key]:
        return _historical(ctx, commit)

    return escape_ledger.Ledger(
        RECORD,
        "blueprint apply",
        lambda _repo, _files: counts,
        at_commit,
        lambda rule: rule.startswith("recipe-shellcheck:"),
    )


def freeze(ctx: Context) -> Fix | None:
    gate = gate_graph.load(ctx)
    hits = measure(ctx)
    base = escape_scan.base_of(ctx.repo)
    if gate is None or hits is None or base is None:
        return None
    counts = _counts(hits, gate.path)
    ledger = _ledger(ctx, counts)
    today = ctx.today or approvals.local_today()
    judged = escape_ledger.judge(ctx.repo, today, ledger)
    if judged.recorded:
        if judged.added or judged.grown or not judged.stale:
            return None
        kept = judged.debt
    else:
        historical = _historical(ctx, base)
        kept = {key: min(count, historical[key]) for key, count in counts.items() if historical[key]}
    body = json.dumps({f"{rule} {path}": count for (rule, path), count in kept.items()}, indent=2, sort_keys=True) + "\n"
    return Fix(edits={RECORD: lambda _text: body}) if judged.recorded else Fix(creates={RECORD: body})


def _recipe_problems(ctx: Context, gate: gate_graph.Gate, hits: list[Hit]) -> list[str]:
    problems = [str(hit) for hit in hits if not hit.linewise]
    counts = _counts(hits, gate.path)
    if counts or ctx.path(RECORD).is_file():
        judged = escape_ledger.judge(ctx.repo, ctx.today or approvals.local_today(), _ledger(ctx, counts))
        if judged.problems:
            problems += [str(hit) for hit in hits if hit.linewise]
            problems += judged.problems
    return problems


def shellcheck(ctx: Context) -> Finding:
    if (blind := gate_unreadable.unreadable(ctx, "its recipe bodies")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.recipes:
        return not_applicable("no gate recipes to read")
    bodies = _bodies(gate)
    if ctx.env.get("SHELLCHECK_OPTS", "").strip():
        problems = ["SHELLCHECK_OPTS can weaken shellcheck; remove it from the environment"]
    else:
        hits = measure(ctx)
        try:
            problems = None if hits is None else _recipe_problems(ctx, gate, hits)
        except ValueError as exc:
            return failing(str(exc), "restore a readable recipe findings record and default branch, then run blueprint apply")
    if problems is None:
        return not_checked(
            "shellcheck is absent or did not finish: the recipe bodies were not linted", "run `just tools` (shellcheck is pinned in mise)"
        )
    if problems:
        return failing(
            f"shellcheck finds in recipe bodies: {', '.join(problems)}",
            "run blueprint apply to freeze historical line findings once or lower the record after fixes; fix new findings. "
            "Only the owner can allow a `# shellcheck disable` (stack.inline-escapes)",
        )
    return passing(f"{len(bodies)} recipe bodies pass shellcheck")
