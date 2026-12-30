from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import gate_graph, own_recipes, render, render_imports
from blueprint.concerns.gate.gate_recipes import CHECK, declared_names
from blueprint.fix import Fix
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing

if TYPE_CHECKING:
    from collections.abc import Callable

ID = "gate.check-managed"


def _holders(repo_files: dict[str, str]) -> list[str]:
    return [rel for rel, text in repo_files.items() if CHECK in declared_names(text)]


def _block_bounds(lines: list[str], at: int) -> tuple[int, int]:
    start = at
    while start > 0 and lines[start - 1].lstrip().startswith(("[", "#")) and not lines[start - 1][:1].isspace():
        start -= 1
    end = at + 1
    while end < len(lines) and lines[end - 1].endswith("\\"):
        end += 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0].isspace()):
        end += 1
    while end > at + 1 and not lines[end - 1].strip():
        end -= 1
    return start, end


def without_check(text: str) -> str:
    lines = text.splitlines()
    while True:
        at = next((i for i, line in enumerate(lines) if line and not line[0].isspace() and CHECK in declared_names(line)), None)
        if at is None:
            break
        start, end = _block_bounds(lines, at)
        del lines[start:end]
        if start < len(lines) and not lines[start].strip():
            del lines[start]
    return "\n".join(lines).strip("\n") + "\n" if any(line.strip() for line in lines) else ""


def _own_steps(ctx: Context) -> list[str]:
    gate = gate_graph.load(ctx)
    if gate is None or CHECK not in gate.recipes:
        return []
    rendered: set[str] = set()
    for text in render.parts(ctx.repo).values():
        rendered |= declared_names(text)
    own = declared_names(own_recipes.own_recipe_text(ctx.repo)) - rendered - {CHECK}
    return sorted(own & set(gate.recipes[CHECK].names))


def check_managed(ctx: Context) -> Finding:
    files = own_recipes.own_recipe_files(ctx.repo)
    if not files:
        return not_applicable("no justfile: gate.one-command reports the missing gate")
    holders = _holders(files)
    if not holders:
        return passing("`just check` is the rendered gate: the repo defines no `check` recipe of its own")
    own = _own_steps(ctx)
    keep = (
        f"; it ran {', '.join(own)}: those stay recipes, wired as `[tool.blueprint.gate] steps = [...]` (gated and skipped like the rest) "
        "or as `check-extra` (always run)"
        if own
        else ""
    )
    return failing(
        f"{', '.join(holders)} defines `check` by hand: the gate's guarantee (steps, inputs, the passed record) is whatever it says{keep}",
        "delete the repo's `check` recipe and use blueprint's: `blueprint apply` shows the swap as a diff and makes it on the owner's yes. "
        "A need the rendered gate lacks is a pyproject `[tool.blueprint.gate]` key or a blueprint gap: file it, do not edit the recipe",
        FixedBy.AUTO,
    )


def replacement(ctx: Context) -> tuple[dict[str, Callable[[str], str]], dict[str, str]] | None:
    files = own_recipes.own_recipe_files(ctx.repo)
    holders = _holders(files)
    if not holders:
        return None
    rendered = render.parts(ctx.repo)
    creates: dict[str, str] = {}
    edits: dict[str, Callable[[str], str]] = {}
    for name, text in rendered.items():
        path = ctx.repo / name
        if not path.is_file():
            creates[name] = text
        elif path.read_text(encoding="utf-8") != text:
            edits[name] = lambda _old, new=text: new
    root = render.justfile_name(ctx.repo)
    for rel in dict.fromkeys([root, *holders]):
        edits[rel] = _swap_edit(rendered if rel == root else None)
    return edits, creates


def _swap_edit(imports: dict[str, str] | None) -> Callable[[str], str]:

    def rewrite(old: str) -> str:
        text = without_check(old)
        return text if imports is None else render_imports.with_parts(text, imports)

    return rewrite


def managed_check(ctx: Context) -> Fix | None:
    swap = replacement(ctx)
    return None if swap is None else Fix(edits=swap[0], creates=swap[1])
