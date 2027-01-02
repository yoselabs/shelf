from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from blueprint import generated, ratchet, sample_data, stack_descriptions, stack_seam
from blueprint.concerns.layout.grouping import proposal
from blueprint.concerns.layout.layout import code_bases
from blueprint.model import Context, Finding, FixedBy, check, failing, is_skipped, not_applicable, passing, walk
from blueprint.profile import load_state
from blueprint.projects import fixture_roots
from blueprint.tools.languages import NODE, PYTHON

ROW = "layout.service-structure"
_STATEMENT = "each service has its stack's layout; a folder holds at most 25 files, a file 800 lines, both as a shrink-only ratchet"
FOLDER_FILES = 25
FILE_WARN = 500
FILE_FAIL = 800
_DATA = frozenset({"testdata", "vendor", "__snapshots__", "migrations"})


@dataclass(frozen=True)
class _Item:
    text: str
    key: str = ""
    number: int = 0
    files: tuple[str, ...] = ()


def services(ctx: Context) -> dict[str, stack_seam.Stack]:
    modules = sorted(load_state(ctx.repo, ctx.today).modules, key=lambda m: m.stack == PYTHON)
    found = {m.path: m.stack for m in modules if m.stack != NODE}
    parts = stack_descriptions.parts(ctx.repo, NODE)
    declared = {module.path for module in modules if module.stack == NODE}
    for part in parts:
        if part.folder in declared:
            found.setdefault(part.folder, part.language)
    for stack, folder in code_bases(ctx.profile):
        if stack != NODE:
            found.setdefault(folder, stack)
    for part in parts:
        found.setdefault(part.folder, part.language)
    known = {path: s for path, name in sorted(found.items()) if (s := stack_seam.stack_for(name)) is not None}
    return {path: s for path, s in known.items() if not s.skips(ctx, path)}


def _relative_to_service(rel: str, path: str) -> str | None:
    if path == ".":
        return rel
    return rel.removeprefix(f"{path}/") if rel.startswith(f"{path}/") else None


def _sizes(ctx: Context, service: stack_seam.Service) -> list[_Item]:
    items: list[_Item] = []
    folders: dict[str, list[str]] = {}
    suffixes = stack_seam.sized_suffixes()
    written = tuple(out.rstrip("/") for entry in generated.entries(ctx.repo).values() for out in entry.outputs)
    roots = fixture_roots(ctx.repo)
    for f in service.files:
        rel = service.at(f)
        if (
            Path(f).suffix in suffixes
            and not _DATA & set(PurePosixPath(f).parts)
            and sample_data.position(rel, roots) is None
            and not is_skipped(rel, written)
        ):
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
    record = ratchet.read_record(ctx.read(ratchet.RECORD))
    held = record.get(ROW) if isinstance(record, dict) else None
    return held if isinstance(held, dict) else {}


def measure(ctx: Context) -> dict[str, int]:
    return {item.key: item.number for item in _inspect(ctx) if item.key}


def ratchets(ctx: Context) -> dict[str, ratchet.Value]:
    sizes = measure(ctx)
    record = ratchet.read_record(ctx.read(ratchet.RECORD))
    return {ROW: sizes} if sizes or (isinstance(record, dict) and ROW in record) else {}


def _failing(ctx: Context) -> tuple[list[_Item], list[str]]:
    frozen = _recorded(ctx)
    items = _inspect(ctx)
    grown = ratchet.grown_keys(frozen, {i.key: i.number for i in items if i.key})
    failed = [i for i in items if not i.key or i.key in grown]
    return failed, [
        f"{i.text} (frozen at {grown[i.key]} in {ratchet.RECORD}; it only shrinks)" if i.key in grown and i.key in frozen else i.text
        for i in failed
    ]


def scan(ctx: Context) -> list[str]:
    return _failing(ctx)[1]


def grouping(ctx: Context, items: list[_Item], found: dict[str, stack_seam.Stack]) -> str:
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
