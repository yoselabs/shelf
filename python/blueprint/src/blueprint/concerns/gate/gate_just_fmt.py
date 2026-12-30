from __future__ import annotations

from blueprint import code_files, gate_graph
from blueprint.fix import Fix
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing, walk

RENDERED = ".config/blueprint"


def _justfiles(ctx: Context, gate: gate_graph.Gate) -> list[str]:
    rendered = [p.relative_to(ctx.repo).as_posix() for p in walk(ctx.path(RENDERED), "*.just")] if ctx.path(RENDERED).is_dir() else []
    return list(dict.fromkeys([gate.path, *rendered, *gate.module_files]))


def _dirty(ctx: Context, gate: gate_graph.Gate) -> list[str] | None:
    dirty: list[str] = []
    just = gate_graph.just_command(ctx)
    for rel in _justfiles(ctx, gate):
        done = ctx.run(just, "--fmt", "--check", "--justfile", rel, timeout=60)
        if done is None:
            return None
        if done.returncode != 0:
            dirty.append(rel)
    return dirty


def format_justfiles(ctx: Context) -> Fix | None:
    gate = gate_graph.load(ctx)
    dirty = None if gate is None else _dirty(ctx, gate)
    if not dirty or any(rel.startswith(f"{RENDERED}/") for rel in dirty):
        return None
    dirty = code_files.authored(dirty, ctx.repo)
    if not dirty:
        return None
    just = gate_graph.just_command(ctx)
    return Fix(commands=[[just, "--fmt", "--justfile", rel] for rel in dirty], command_files=dirty)


def just_fmt(ctx: Context) -> Finding:
    gate = gate_graph.load(ctx)
    if gate is None:
        return not_applicable("no gate: gate.one-command reports the missing one")
    dirty = _dirty(ctx, gate)
    if dirty is None:
        return not_applicable("just did not answer: gate.runner reports it")
    if not dirty:
        return passing(f"`just --fmt --check` passes on {len(_justfiles(ctx, gate))} justfile(s)")
    named = ", ".join(dirty)
    if any(rel.startswith(f"{RENDERED}/") for rel in dirty):
        return failing(
            f"`just --fmt --check` fails on {named}",
            "a rendered part that is not fmt-clean is a renderer defect: fix the render in packages/blueprint",
            FixedBy.AGENT,
        )
    fix = " && ".join(f"just --fmt --justfile {rel}" for rel in dirty)
    return failing(f"`just --fmt --check` fails on {named}", fix, FixedBy.AUTO)
