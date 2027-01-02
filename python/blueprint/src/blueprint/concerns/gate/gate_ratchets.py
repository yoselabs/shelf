from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files, config, coverage_lint, ratchet
from blueprint.concerns.gate import gate_input_names, gate_inputs
from blueprint.concerns.layout import structure
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing
from blueprint.stacks.node import node_gate
from blueprint.stacks.node.floor import javascript
from blueprint.stacks.node.tools import biome, node_commands

if TYPE_CHECKING:
    from collections.abc import Mapping


def _formatted(repo: Path, rel: str, text: bytes, env: Mapping[str, str]) -> bytes:
    plans = [part for part in node_gate.plans(repo) if part.folder == "." or rel.startswith(f"{part.folder}/")]
    covered = [part for part in plans if node_gate.biome_config(repo, part.folder)]
    with tempfile.TemporaryDirectory() as folder:
        if covered:
            part = max(covered, key=lambda part: len(part.folder))
            where = repo / part.folder
            argv = [*node_commands.EXEC, biome.NAME, "format"]
        else:
            where = repo
            settings = {**javascript.biome_base(), "files": {"includes": ["**"]}}
            (Path(folder) / biome.JSON).write_text(json.dumps(settings), encoding="utf-8")
            argv = [biome.NAME, "format", f"--config-path={folder}"]
        done = stream_proc.completed(
            [*argv, f"--stdin-file-path={repo / rel}"], input=text, cwd=where, env=dict(env), capture_output=True, check=False, timeout=1800
        )
        if done.returncode:
            message = f"cannot format base {rel}: {done.stderr.decode()}"
            raise ValueError(message)
        return done.stdout


def base_measures(repo: Path, env: Mapping[str, str]) -> ratchet.Measurements:
    def measure(tree: Path) -> dict[str, ratchet.Value]:
        ctx = coverage_lint.context(tree, env)
        sizes = structure.measure(ctx)
        current = structure.measure(coverage_lint.context(repo, env))
        for rel in current:
            path = tree / rel
            if (
                not path.is_file()
                or code_files.blueprint_owned(rel)
                or path.suffix not in {".css", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
            ):
                continue
            held = (repo / rel).read_bytes()
            before = path.read_bytes()
            if before == held:
                continue
            if _formatted(repo, rel, held, env) != held:
                continue
            lines = _formatted(repo, rel, before, env).count(b"\n")
            sizes.pop(rel, None)
            if lines > structure.FILE_FAIL:
                sizes[rel] = lines
        return {gate_input_names.ROW: gate_inputs.input_orphans(ctx), structure.ROW: sizes} | node_gate.coverage_ratchets(repo)

    return measure


def ratchets(ctx: Context) -> Finding:
    if why := node_gate.coverage_problem(ctx.repo):
        return failing(why, "restore the floor and run `blueprint gate ratchet --lock`", FixedBy.AGENT)
    entries = config.state(ctx.repo)[0].ratchets
    own = gate_inputs.input_ratchet(ctx) | structure.ratchets(ctx) | node_gate.coverage_ratchets(ctx.repo)
    if not entries and not own and not (ctx.repo / ratchet.RECORD).is_file():
        return not_applicable("no [[ratchet]] declared")
    found = ratchet.judge(
        ctx.repo,
        entries,
        ratchet.spawn(ctx.repo, ctx.env),
        env=ctx.env,
        own=ratchet.Owned(own, base_measures(ctx.repo, ctx.env)),
    )
    if found.problems:
        return failing(
            "; ".join(found.problems),
            "fix what grew (a ratchet only shrinks), or fix the command; never raise the number in .config/ratchets.json",
            FixedBy.AGENT,
        )
    if unrecorded := [name for name in found.unrecorded if name not in own]:
        return failing(
            f"no record yet for {', '.join(unrecorded)}",
            "run `blueprint gate ratchet --lock`: it writes the current numbers as the baseline",
            FixedBy.AGENT,
        )
    tail = f"; {', '.join(found.lowerable)} can be locked lower with `blueprint gate ratchet --lock`" if found.lowerable else ""
    return passing(f"{len(entries) + len(own)} ratchet(s) at or below their record{tail}")
