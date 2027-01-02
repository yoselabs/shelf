from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import code_files, sample_data, stack_descriptions
from blueprint.model import Finding, failing, not_applicable, passing
from blueprint.profile import load_state
from blueprint.projects import fixture_roots

if TYPE_CHECKING:
    from blueprint.model import Context

_SHOWN = 10


def code_owned(ctx: Context) -> Finding:
    found = code_files.code_files(ctx.repo, ctx.listing())
    if found is None:
        return ctx.not_a_repository()
    roots = fixture_roots(ctx.repo)
    found = [file for file in found if sample_data.position(file.path, roots) is None]
    if not found:
        return not_applicable("no code file")
    modules = tuple((m.path, m.stack) for m in load_state(ctx.repo, ctx.today).modules if m.stack != code_files.NODE)
    modules += tuple((part.folder, part.language) for part in stack_descriptions.parts(ctx.repo, code_files.NODE))
    loose = [f for f in found if not code_files.owned(f, modules)]
    excepted = code_files.exceptions(ctx.repo, ctx.today)
    loose = [f for f in loose if not (excepted(f.path) and ctx.excused(code_files.ROW, f.path))]
    if not loose:
        return passing(f"{len(found)} code file(s), each in a module")
    shown = ", ".join(f.path for f in loose[:_SHOWN]) + (f" and {len(loose) - _SHOWN} more" if len(loose) > _SHOWN else "")
    unread = [f.path for f in loose if f.language == code_files.UNKNOWN]
    note = f" No linter reads the interpreter of {', '.join(unread[:_SHOWN])}: rewrite it in a language blueprint lints." if unread else ""
    return failing(
        f"{len(loose)} of {len(found)} code file(s) in no [[module]]: {shown}",
        "declare in .config/blueprint.toml a [[module]] (path, stack; no project file needed): "
        f'stack = "{code_files.PYTHON}", "{code_files.NODE}" or "{code_files.SHELL}" '
        f"above each, or delete the file; an exception uses `blueprint exception add override {code_files.ROW} "
        "--scope <path> --reason <why> --expires <date>`; ask the owner in chat, then "
        f'`blueprint exception yes <id> --said "<their words>"`.{note}',
    )
