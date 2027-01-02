from __future__ import annotations

import difflib
import json
import tomllib
from typing import TYPE_CHECKING

from blueprint import ratchet
from blueprint.fix import Fix
from blueprint.model import Context, Finding, failing, not_applicable, passing, toml_table
from blueprint.stacks.node import node_gate
from blueprint.toml_spans import Spans

if TYPE_CHECKING:
    from collections.abc import Callable

ROW = "gate.input-names"


def declarations(text: str) -> set[str]:
    data = tomllib.loads(text)
    return (
        {key for key, value in data.items() if isinstance(value, list)}
        | set(toml_table(data.get("narrow")))
        | set(toml_table(data.get("wide")))
    )


def renamed(ctx: Context) -> dict[str, str]:
    plans = node_gate.plans(ctx.repo)
    if len(plans) != 1:
        return {}
    return {old: new for old, new in plans[0].inputs_keys.items() if old != new}


def measure(ctx: Context, steps: tuple[str, ...], file: str) -> dict[str, int]:
    if not steps:
        return {}
    names = declarations(ctx.read(file) or "")
    return dict.fromkeys(sorted((names - set(steps)) | (names & renamed(ctx).keys())), 1)


def judge(ctx: Context, steps: tuple[str, ...], file: str) -> Finding:
    if not steps:
        return not_applicable("the gate runs no `steps`")
    record = ratchet.read_record(ctx.read(ratchet.RECORD))
    if isinstance(record, ratchet.Unreadable):
        return failing(f"{ratchet.RECORD}: {record.why}", "repair the ratchet record")
    held = record.get(ROW, {})
    if not isinstance(held, dict):
        return failing(f"{ROW} in {ratchet.RECORD} must hold counts by step name", "repair the ratchet record")
    found = measure(ctx, steps, file)
    moves = renamed(ctx)
    bad = set(ratchet.grown_keys(held, found)) | (set(found) & moves.keys())
    if not bad:
        return passing(f"input declarations name live steps; {len(found)} historical orphans frozen in {ratchet.RECORD}")
    evidence = []
    for name in sorted(bad):
        likely = moves.get(name)
        if likely is None:
            matches = difflib.get_close_matches(name, sorted(steps), n=1, cutoff=0.5)
            likely = matches[0] if matches else None
        problem = "was renamed by blueprint" if name in moves else "names no step"
        evidence.append(f"`{name}` {problem}" + (f"; likely `{likely}`" if likely else ""))
    return failing(
        f"{file}: " + "; ".join(evidence),
        "run `blueprint apply`: repair blueprint's known renames and record existing unknown names once; "
        "remove new orphan declarations or name their live step",
    )


def _merge(data: dict[str, object], spans: Spans, path: tuple[str, ...], new: str) -> list[tuple[int, int, str]] | None:
    old, prefix = path[-1], path[:-1]
    table = toml_table(data.get(prefix[0])) if prefix else data
    patches: list[tuple[int, int, str]] = []
    if prefix:
        if table[old] != table[new]:
            return None
    else:
        if old in toml_table(data.get("narrow")) or new in toml_table(data.get("narrow")):
            return None
        previous, current = table[old], table[new]
        if not isinstance(previous, list) or not isinstance(current, list):
            return None
        start, end = spans.ranges[new,][0]
        patches.append((start, end, json.dumps(list(dict.fromkeys([*current, *previous])))))
    patches.append((spans.keys[path][0].start, spans.ranges[path][0][1], ""))
    return patches


def _rewrite(text: str, moves: dict[str, str]) -> str | None:
    data = tomllib.loads(text)
    spans = Spans(text)
    patches: list[tuple[int, int, str]] = []
    for old, new in moves.items():
        for prefix in ((), ("narrow",), ("wide",)):
            table = data if not prefix else toml_table(data.get(prefix[0]))
            if old not in table:
                continue
            path = (*prefix, old)
            if new in table:
                merged = _merge(data, spans, path, new)
                if merged is None:
                    return None
                patches.extend(merged)
            else:
                key = spans.keys[path][0]
                patches.append((key.start, key.end, json.dumps(new)))
    for start, end, replacement in sorted(patches, reverse=True):
        text = text[:start] + replacement + text[end:]
    tomllib.loads(text)
    return text


def repair(ctx: Context, steps: tuple[str, ...], file: str) -> Fix | None:
    text = ctx.read(file) or ""
    found = measure(ctx, steps, file)
    moves = {old: new for old, new in renamed(ctx).items() if old in found}
    rewritten = _rewrite(text, moves) if moves else text
    if rewritten is None:
        return None
    record = ratchet.read_record(ctx.read(ratchet.RECORD))
    if isinstance(record, ratchet.Unreadable):
        return None
    edits: dict[str, Callable[[str], str]] = {file: lambda _text: rewritten} if rewritten != text else {}
    creates = {}
    if ROW not in record:
        record[ROW] = {name: count for name, count in found.items() if name not in moves}
        body = json.dumps(record, indent=2, sort_keys=True) + "\n"
        if ctx.read(ratchet.RECORD) is None:
            creates[ratchet.RECORD] = body
        else:
            edits[ratchet.RECORD] = lambda _text: body
    return Fix(edits=edits, creates=creates) if edits or creates else None
