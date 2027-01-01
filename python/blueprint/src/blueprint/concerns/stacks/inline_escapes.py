from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import approvals, escape_ledger
from blueprint.fix import Fix
from blueprint.model import Context, Finding, FixedBy, check, failing, not_checked, passing

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint import setting_scan

_ID = "stack.inline-escapes"
_GENERATED_RULES = frozenset(
    {"dependency-cruiser.forbidden.@item", "dependency-cruiser.allowed.@item", "dependency-cruiser.required.@item"}
)
_STATEMENT = (
    "no silencer comment, excuse construct, ignore in tool settings, source hidden by data-folder names or symlinks "
    "or file outside checked TypeScript programs beyond the shrink-only records or the owner's "
    "[[approval]], per rule and file"
)
_NEW = (
    f"remove the comment or construct and fix what it excused: a broad except, a cast, an Any, a skip or a patch of your own code means "
    "the code or the test needs changing. Move runtime code out of data folders and replace source symlinks with regular files. "
    "Include uncovered TypeScript files in a program the gate checks. Only the owner can allow one: "
    f"`blueprint exception add approval <rule> --file <file> --count <n> --reason <why>`; {approvals.ASK}"
)
_LOCK = (
    f"run `{escape_ledger.LOCK_COMMAND}` and commit {escape_ledger.RECORD}, {escape_ledger.CONSTRUCTS}, "
    f"{escape_ledger.SETTINGS_RECORD}, {escape_ledger.SOURCE_PATHS.record} and {escape_ledger.PROGRAMS.record} "
    "(`git add` a renamed file first)"
)


def judge(ctx: Context) -> Finding:
    today = ctx.today or approvals.local_today()
    totals: list[str] = []
    skipped: list[setting_scan.Skipped] = []
    problems: list[str] = []
    needs_fix = False
    history = escape_ledger.History(ctx.repo)
    try:
        for ledger, what in escape_ledger.LEDGERS:
            judged = escape_ledger.judge(ctx.repo, today, ledger, escape_ledger.View(ctx.listing(), history=history))
            totals.append(f"{judged.total} {what}")
            skipped.extend(judged.skipped)
            problems += judged.problems
            needs_fix = needs_fix or bool(judged.grown or (judged.recorded and judged.added))
    except ValueError as exc:
        return failing(str(exc), _LOCK, FixedBy.AGENT)
    notes = "".join(f"; {note.message}" for note in skipped)
    if not problems:
        evidence = f"{', '.join(totals)}, none above the record or an approval{notes}"
        if any(note.key not in _GENERATED_RULES for note in skipped):
            return not_checked(evidence)
        ctx.notices.extend(f"{_ID}: {note.message}" for note in skipped)
        return passing(evidence)
    return failing(
        escape_ledger.summary(tuple(problems)) + notes,
        f"{_NEW}. Then {_LOCK}" if needs_fix else _LOCK,
        FixedBy.AGENT,
    )


def _freeze_judgment(ctx: Context, ledger: escape_ledger.Ledger) -> escape_ledger.Judged | str:
    try:
        return escape_ledger.judge(ctx.repo, ctx.today or approvals.local_today(), ledger)
    except ValueError as exc:
        return str(exc)


def _lower_programs(ctx: Context) -> dict[str, Callable[[str], str]]:
    ledger = escape_ledger.PROGRAMS
    judged = _freeze_judgment(ctx, ledger)
    if isinstance(judged, str) or not judged.recorded:
        return {}
    written = escape_ledger.recorded_counts(ledger.record, (ctx.repo / ledger.record).read_text(encoding="utf-8"))
    kept = {key: min(n, judged.debt.get(key, 0)) for key, n in written.items() if judged.debt.get(key, 0)}
    if kept == written:
        return {}
    body = json.dumps({f"{rule} {path}": n for (rule, path), n in kept.items()}, indent=2, sort_keys=True) + "\n"
    return {ledger.record: lambda _text: body}


def freeze_settings(ctx: Context) -> Fix | None:
    creates: dict[str, str] = {}
    edits = _lower_programs(ctx)
    for ledger, _ in escape_ledger.LEDGERS:
        judged = _freeze_judgment(ctx, ledger)
        if isinstance(judged, str):
            return None
        if judged.recorded and (ledger not in {escape_ledger.SETTINGS, escape_ledger.PROGRAMS} or not judged.new_rules):
            continue
        if judged.grown or not judged.debt or (judged.recorded and set(judged.added) - set(judged.new_rules)):
            continue
        record = {f"{rule} {path}": count for (rule, path), count in judged.debt.items()}
        body = json.dumps(record, indent=2, sort_keys=True) + "\n"
        if judged.recorded:
            edits[ledger.record] = lambda _text, body=body: body
        else:
            creates[ledger.record] = body
    return Fix(creates=creates, edits=edits) if creates or edits else None


check(_ID, _STATEMENT, version=2, layer="stack", fix=freeze_settings)(judge)
