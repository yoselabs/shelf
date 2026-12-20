"""The lint the gate runs, over the files a fix newly put inside a linter's reach (shelf-nbmm.185).

A fix that widens coverage (`hidden_files_fix`) turns code nobody linted into code the gate lints, so `just check` can go red on the
first run after it. Apply asks the tool once, over those paths only, offline and within a bounded time, and tells one of three things:
clean, red (a card: how many, the safe autofix, a dated waiver instead), or not checked (the tool could not run: the install fix).
It never installs anything and never says clean when the tool did not run.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import hidden_files, node_gate, owner_card
from blueprint.model import Context
from blueprint.profile import detect, load_state
from blueprint.tools import biome as biome_tool
from blueprint.tools import ruff as ruff_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date
    from pathlib import Path

    from blueprint.tools import Covered

LIMIT = 120  # seconds one tool may take over the newly covered paths
_DIAGNOSTIC = re.compile(r"^::(?:error|warning) .*?\bfile=(?P<file>[^,:]+)")  # the github reporter of both tools; an info is no failure
_SHOWN = 4
_NOTE = 120  # characters of the tool's own words shown when it could not run


@dataclass(frozen=True)
class Outcome:
    """`kind`: clean, red or not-checked; `text`: what apply prints; `note`: the clause for the closing line (empty when clean)."""

    kind: str
    text: str
    note: str = ""


def _argv(tool: str, where: Path, folder: str, paths: tuple[str, ...], config: tuple[str, ...] = ()) -> tuple[list[str], str, str, str]:
    """`(check command, safe autofix, setup that makes the tool runnable, program)` for `tool` over `paths` run in `where`.

    The autofix also names the tool's `config` files: the folder's config is a file Biome lints and formats too, and the fix may have
    rewritten it (fda: `biome check --write dev tests` left `biome.jsonc` red)."""
    quoted = " ".join(shlex.quote(p) for p in (*paths, *config))
    if tool == biome_tool.TOOL.id:
        runner = node_gate.RUN.split()
        check = [*runner, *biome_tool.CI.split(), "--reporter=github", *paths]
        fix = f"{node_gate.RUN} {biome_tool.WRITE} {quoted}"
        fix = fix if folder == "." else f"cd {shlex.quote(folder)} && {fix}"
        return check, fix, biome_tool.SETUP, runner[0]
    check = ruff_tool.uv_run(str(where), ruff_tool.CHECK, "--output-format=github", *paths)
    fix = ruff_tool.in_folder(folder, " ".join(ruff_tool.uv_run(".", ruff_tool.FIX)) + f" {quoted}")
    return check, fix, ruff_tool.SETUP, "uv"


def _waive_paths(covered: Covered, today: date) -> owner_card.Option:
    base = "" if covered.folder == "." else f"{covered.folder}/"
    keys = "\n".join(f'"{base}{p}/*" = {{ reason = "<why>", until = {owner_card.waiver_until(today)} }}' for p in covered.paths[:_SHOWN])
    where = "files.includes of the Biome config" if covered.tool == biome_tool.TOOL.id else "the ruff exclude lists (put the entry back)"
    return owner_card.Option(
        "waive with an expiry",
        "the paths leave the gate again until the date, then the row asks for the reason or the fix",
        f"take the paths out of {where}, and add to {hidden_files.ALLOW_FILE}:\n[allow]\n{keys}",
    )


def context(repo: Path, env: Mapping[str, str]) -> Context:
    """The process runner a check reads through, for `repo` with `env`."""
    state = load_state(repo)
    return Context(repo=repo, profile=detect(repo, state), settings=state.settings, env=dict(env))


def check(ctx: Context, covered: tuple[Covered, ...], today: date) -> Outcome:
    """Run each tool over its newly covered paths; the worst outcome wins (red over not-checked over clean)."""
    outcomes = [_lint_one(ctx, c, today) for c in covered]
    for kind in ("red", "not-checked"):
        hit = [o for o in outcomes if o.kind == kind]
        if hit:
            return Outcome(kind, "\n".join(o.text for o in hit), "; ".join(o.note for o in hit))
    return Outcome("clean", "\n".join(o.text for o in outcomes))


def _lint_one(ctx: Context, covered: Covered, today: date) -> Outcome:
    where = ctx.repo / covered.folder
    config = tuple(n for n in biome_tool.FILES if (where / n).is_file()) if covered.tool == biome_tool.TOOL.id else ()
    argv, fix, setup, program = _argv(covered.tool, where, covered.folder, covered.paths, config)
    named = f"{covered.tool} over {', '.join(covered.paths[:_SHOWN])} in {covered.folder}"
    done = ctx.run_fresh(*argv, timeout=LIMIT, cwd=where)
    if done is None:
        seen = any(a[0] == argv[0] for a, _ in ctx.timeouts)
        why = f"{program} did not answer within {LIMIT}s" if seen else f"{program} is not on PATH"
        return _not_checked(named, why, setup, covered)
    found = [m.group("file") for line in done.stdout.splitlines() if (m := _DIAGNOSTIC.match(line))]
    if found:
        files = sorted(set(found))
        head = f"{len(found)} errors in {len(files)} files: newly linted code fails lint ({named})"
        card = owner_card.Card(
            "apply",
            head,
            tuple(files[:_SHOWN]) + ((f"and {len(files) - _SHOWN} more",) if len(files) > _SHOWN else ()),
            (
                owner_card.Option("autofix the safe ones", "what the tool cannot fix safely stays red, for you or an agent", fix),
                _waive_paths(covered, today),
            ),
            f"A edits the files; B is kept in {hidden_files.ALLOW_FILE}",
        )
        return Outcome("red", owner_card.render(card), f"newly covered code fails lint ({len(found)} errors in {len(files)} files)")
    if done.returncode == 0:
        return Outcome("clean", f"apply: newly covered code lint clean ({named})")
    words = next((ln.strip() for ln in (done.stderr + done.stdout).splitlines() if ln.strip()), f"exit {done.returncode}")
    return _not_checked(named, f"{program} ran but gave no verdict: {words[:_NOTE]}", setup, covered)


def _not_checked(named: str, why: str, setup: str, covered: Covered) -> Outcome:
    where = f" in {covered.folder}" if covered.folder != "." else ""
    text = f"apply: newly covered code not checked ({named}): {why}; run `{setup}`{where}, then `just check`"
    return Outcome("not-checked", text, "newly covered code not lint-checked")
