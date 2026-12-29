from __future__ import annotations

from blueprint import gate_graph
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing, walk

RENDERED = ".config/blueprint"


def _justfiles(ctx: Context, gate: gate_graph.Gate) -> list[str]:
    rendered = [p.relative_to(ctx.repo).as_posix() for p in walk(ctx.path(RENDERED), "*.just")] if ctx.path(RENDERED).is_dir() else []
    return list(dict.fromkeys([gate.path, *rendered, *gate.module_files]))


def just_fmt(ctx: Context) -> Finding:
    gate = gate_graph.load(ctx)
    if gate is None:
        return not_applicable("no gate: gate.one-command reports the missing one")
    files = _justfiles(ctx, gate)
    dirty: list[str] = []
    for rel in files:
        done = ctx.run(gate_graph.just_command(ctx), "--fmt", "--check", "--justfile", rel, timeout=60)
        if done is None:
            return not_applicable("just did not answer: gate.runner reports it")
        if done.returncode != 0:
            dirty.append(rel)
    if not dirty:
        return passing(f"`just --fmt --check` passes on {len(files)} justfile(s)")
    named = ", ".join(dirty)
    if any(rel.startswith(f"{RENDERED}/") for rel in dirty):
        return failing(
            f"`just --fmt --check` fails on {named}",
            "a rendered part that is not fmt-clean is a renderer defect: fix the render in packages/blueprint",
            FixedBy.AGENT,
        )
    fix = " && ".join(f"just --fmt --justfile {rel}" for rel in dirty)
    return failing(f"`just --fmt --check` fails on {named}", fix, FixedBy.AUTO)
