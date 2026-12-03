"""Gate just-fmt: every justfile the gate runs through is the text `just --fmt` writes (shelf-zc4m.12)."""

from __future__ import annotations

from blueprint import gate_graph
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing, walk

RENDERED = ".config/blueprint"


def _justfiles(ctx: Context, root_file: str) -> list[str]:
    """The root justfile, each rendered part under `.config/blueprint`, and each folder's `mod.just`, as repo-relative paths."""
    rendered = [p.relative_to(ctx.repo).as_posix() for p in walk(ctx.path(RENDERED), "*.just")] if ctx.path(RENDERED).is_dir() else []
    modules = [p.relative_to(ctx.repo).as_posix() for p in walk(ctx.repo, "mod.just")]
    return list(dict.fromkeys([root_file, *rendered, *modules]))


def just_fmt(ctx: Context) -> Finding:
    """`just --fmt --check` passes on the justfile, its rendered parts and its modules (it reads one file per call, imports excluded)."""
    gate = gate_graph.load(ctx)
    if gate is None:
        return not_applicable("no gate: gate.one-command reports the missing one")
    files = _justfiles(ctx, gate.path)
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
