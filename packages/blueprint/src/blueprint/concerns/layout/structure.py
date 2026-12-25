"""`layout.service-structure`: each service has the shape its stack expects, and no folder or file outgrows its number (ADR 0043).

A service is a `[[module]]` path or a detected code base (the repo root counts: path "."). The shape comes from the stack the service
belongs to (`blueprint.stack_seam`, one module per language); a stack no module registered is no service here.
A folder over 25 code files fails; a code file over 500 lines warns (a notice), over 800 fails. The numbers are a shrink-only ratchet:
an oversize folder or file recorded in `.config/ratchets.json` may not grow, a new one fails. `measure` is what `blueprint gate
ratchet --lock` records. A failing oversize folder also gets a proposed grouping (`grouping`), appended to the fix: advice only.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from blueprint import ratchet, stack_seam
from blueprint.concerns.layout.grouping import proposal
from blueprint.concerns.layout.layout import code_bases
from blueprint.model import Context, Finding, FixedBy, check, failing, not_applicable, passing, walk
from blueprint.profile import load_state
from blueprint.tools.languages import PYTHON

ROW = "layout.service-structure"
_STATEMENT = "each service has its stack's layout; a folder holds at most 25 files, a file 800 lines, both as a shrink-only ratchet"
FOLDER_FILES = 25
FILE_WARN = 500
FILE_FAIL = 800
# Data a service ships or tests with, never its code: a flat folder of fixtures is no missing boundary.
_DATA = frozenset({"fixtures", "testdata", "vendor", "__snapshots__", "migrations"})


@dataclass(frozen=True)
class _Item:
    """One finding: `key` and `number` when it is a size over its cap (a ratchet key), no key when it is a layout problem."""

    text: str
    key: str = ""
    number: int = 0
    files: tuple[str, ...] = ()  # an oversize folder's code files, repo-relative: what a grouping proposal reads


def services(ctx: Context) -> dict[str, stack_seam.Stack]:
    """`{path: stack}` of every service: a declared `[[module]]` first, then each detected code base ("." is the repo root)."""
    # A folder holding two languages is declared once per stack: the python service's layout is the one judged.
    modules = sorted(load_state(ctx.repo, ctx.today).modules, key=lambda m: m.stack == PYTHON)
    found = {m.path: m.stack for m in modules}
    for stack, folder in code_bases(ctx.profile):
        found.setdefault(folder, stack)
    known = {path: s for path, name in sorted(found.items()) if (s := stack_seam.stack_for(name)) is not None}
    return {path: s for path, s in known.items() if not s.skips(ctx, path)}


def _relative_to_service(rel: str, path: str) -> str | None:
    """`rel` relative to the service `path`, or None when it is outside it."""
    if path == ".":
        return rel
    return rel.removeprefix(f"{path}/") if rel.startswith(f"{path}/") else None


def _sizes(ctx: Context, service: stack_seam.Service) -> list[_Item]:
    """Folder and file sizes over the service's code files that pass a cap; a 500-line file is a notice."""
    items: list[_Item] = []
    folders: dict[str, list[str]] = {}
    suffixes = stack_seam.sized_suffixes()
    for f in service.files:
        if Path(f).suffix in suffixes and not _DATA & set(PurePosixPath(f).parts):
            rel = service.at(f)
            folders.setdefault(PurePosixPath(f).parent.as_posix(), []).append(rel)
            if (ctx.repo / rel).stat().st_size > FILE_WARN and ctx.excused(ROW, rel) is None:
                lines = (ctx.repo / rel).read_bytes().count(b"\n")
                if lines > FILE_FAIL:
                    items.append(_Item(f"{rel} is {lines} lines, over {FILE_FAIL}: split it", rel, lines))
                elif lines > FILE_WARN:
                    ctx.notices.append(f"{rel} is {lines} lines, over {FILE_WARN} (warns; over {FILE_FAIL} fails)")
    for folder, held in sorted(folders.items()):
        rel = service.at(folder) if folder != "." else service.path
        count = len(held)
        if count > FOLDER_FILES and ctx.excused(ROW, rel) is None:
            text = f"{rel}/ holds {count} files, over {FOLDER_FILES}: group them into folders"
            items.append(_Item(text, f"{rel}/", count, tuple(sorted(held))))
    return items


def _inspect(ctx: Context) -> list[_Item]:
    """What every service shows: its stack's layout problems, then the sizes over a cap, service by service."""
    files = [p.relative_to(ctx.repo).as_posix() for p in walk(ctx.repo, "*", None, ctx.profile.ignore)]
    found = services(ctx)
    items: list[_Item] = []
    for path, stack in found.items():
        others = [p for p in found if p != path and (path == "." or p.startswith(f"{path}/"))]
        inside = tuple(
            r
            for f in files
            if (r := _relative_to_service(f, path)) is not None and not any(_relative_to_service(f, o) is not None for o in others)
        )
        service = stack_seam.Service(path, inside)
        items += [_Item(problem) for problem in stack.layout(service)] + _sizes(ctx, service)
    return items


def _recorded(ctx: Context) -> dict[str, int]:
    """The numbers `.config/ratchets.json` freezes for this row; none when the record is absent, unreadable or of another shape."""
    record = ratchet.read_record(ctx.read(ratchet.RECORD))
    held = record.get(ROW) if isinstance(record, dict) else None
    return held if isinstance(held, dict) else {}


def measure(ctx: Context) -> dict[str, int]:
    """The sizes over a cap, by path: a file's lines and a folder's file count. What the ratchet record holds."""
    return {item.key: item.number for item in _inspect(ctx) if item.key}


def _failing(ctx: Context) -> tuple[list[_Item], list[str]]:
    """The items that fail the row and their lines: a layout problem, or a size over a cap that grew past its record."""
    frozen = _recorded(ctx)
    items = _inspect(ctx)
    grown = ratchet.grown_keys(frozen, {i.key: i.number for i in items if i.key})
    failed = [i for i in items if not i.key or i.key in grown]
    return failed, [
        f"{i.text} (frozen at {grown[i.key]} in {ratchet.RECORD}; it only shrinks)" if i.key in grown and i.key in frozen else i.text
        for i in failed
    ]


def scan(ctx: Context) -> list[str]:
    """The problem lines of every service."""
    return _failing(ctx)[1]


def grouping(ctx: Context, items: list[_Item], found: dict[str, stack_seam.Stack]) -> str:
    """The proposed grouping of each failing oversize folder, by the stack of the deepest service holding it; "" when there is none."""
    advice: list[str] = []
    for item in items:
        if item.files:
            holding = [p for p in found if p == "." or item.key.startswith(f"{p}/")]
            stack = found[max(holding, key=lambda p: (p != ".", len(p)))]
            folder = PurePosixPath(item.files[0]).parent.as_posix()
            if text := proposal(item.key, stack.imports(ctx, folder, item.files)):
                advice.append(text)
    return "\n".join(advice)


def judge(ctx: Context) -> Finding:
    """Pass when every service has its stack's layout and no size grew past its record; else name each offender."""
    found = services(ctx)
    for stack in stack_seam.LAYOUTS.values():
        ctx.notices.extend(stack.notes(ctx, frozenset(p for p, s in found.items() if s is stack)))
    if not found:
        return not_applicable("no service to judge")
    items, problems = _failing(ctx)
    if not problems:
        where = "; ".join(f"{p if p != '.' else 'repo root'} ({s.id})" for p, s in found.items())
        return passing(f"{where} each have their stack's layout")
    standards = "; ".join(f"{s.id}: {s.standard}" for s in dict.fromkeys(found.values()) if s.standard)
    advice = grouping(ctx, items, found)
    proposed = f"\n{advice}" if advice else ""
    return failing(
        "; ".join(problems),
        f"{standards + '; ' if standards else ''}split a folder past 25 files into feature folders and a file past 800 lines along its "
        f"seams; an oversize one already there is frozen by `blueprint gate ratchet --lock` and may only shrink{proposed}",
        FixedBy.OWNER,
    )


check(ROW, _STATEMENT, layer="stack")(judge)
