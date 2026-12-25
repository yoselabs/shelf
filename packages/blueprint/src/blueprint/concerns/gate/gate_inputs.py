from __future__ import annotations

import tomllib

from blueprint import gate_graph, parts_folder
from blueprint.concerns.gate import gate_unreadable
from blueprint.model import Context, Finding, failing, not_applicable, passing

FILE = ".config/gate-inputs.toml"
ROOT_FILE = "gate-inputs.toml"
DEFAULTS = f"{parts_folder.FOLDER}/{parts_folder.STEP_INPUTS}"
_LEGACY_DEFAULTS = f"{parts_folder.LEGACY}/{parts_folder.STEP_INPUTS}"


def _defaults(ctx: Context) -> str | None:
    text = ctx.read(DEFAULTS)
    return text if text is not None else ctx.read(_LEGACY_DEFAULTS)


def own_file(ctx: Context) -> str:
    return ROOT_FILE if ctx.read(FILE) is None and ctx.read(ROOT_FILE) is not None else FILE


def _lists(text: str | None) -> dict[str, list[object]]:
    return {k: v for k, v in tomllib.loads(text or "").items() if isinstance(v, list) and v}


def step_inputs(ctx: Context) -> Finding:
    if (blind := gate_unreadable.unreadable(ctx, "the gate's step inputs")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    if gate is None or not gate.stepped:
        return not_applicable("the gate runs no `steps`")
    known = set(_lists(_defaults(ctx))) | set(_lists(ctx.read(own_file(ctx))))
    missing = [s for s in gate.stepped if s not in known]
    if missing:
        return failing(
            f"{', '.join(missing)}: no default inputs from the blueprint and none in {own_file(ctx)}, so every commit runs them", _REMEDY
        )
    return passing(f"{len(gate.stepped)} steps have inputs (the blueprint's defaults plus this repo's exceptions)")


_REMEDY = (
    f"run `blueprint gate render` (it writes {DEFAULTS}, the defaults of the steps it knows); for a step of your own add "
    f'`<step> = ["<glob>", ...]` to {FILE}: the files it reads (fnmatch, `*` crosses `/`); `["*"]` when it reads the whole repo. '
    "A step none of whose inputs changed is not started (gate-runner)"
)


def narrowed_inputs(ctx: Context) -> Finding:
    text = ctx.read(own_file(ctx))
    narrow = tomllib.loads(text).get("narrow") if text else None
    if not isinstance(narrow, dict) or not narrow:
        return not_applicable("no step narrows its default inputs")
    lists, defaults = _lists(text), _lists(_defaults(ctx))
    bad = [f"{step}: {why}" for step, reason in narrow.items() if (why := _narrow_fault(step, reason, lists, defaults))]
    if bad:
        return failing(f"[narrow] in {own_file(ctx)} is wrong: {'; '.join(bad)}", _NARROW_REMEDY)
    return passing(f"{len(narrow)} steps narrow their default inputs, each with its reason")


def _narrow_fault(step: str, reason: object, lists: dict[str, list[object]], defaults: dict[str, list[object]]) -> str:
    if not isinstance(reason, str) or len(reason.strip()) < _MIN_REASON or _trivial(reason):
        return "no reason (a sentence saying which files the step cannot read)"
    if step not in lists:
        return f"no `{step} = [...]` list to replace the default with"
    if step not in defaults:
        return "the blueprint has no default to narrow (a step of your own just declares its list)"
    return ""


_MIN_REASON = 12
_PLACEHOLDERS = frozenset(
    {"todo", "tbd", "fixme", "wip", "na", "n/a", "none", "nothing", "no reason", "same", "same as above", "because", "reason", "later",
     "to be decided", "to be decided later", "not applicable", "unknown", "yes", "no", "ok", "x"}
)  # fmt: skip


def _trivial(reason: str) -> bool:
    text = " ".join(reason.lower().split()).strip(" .-:;,!?")
    words = text.split()
    return text in _PLACEHOLDERS or (len(set(words)) == 1 and words[0] in _PLACEHOLDERS) or len(set(text.replace(" ", ""))) <= 2


_NARROW_REMEDY = (
    f'a narrowed step is `<step> = ["<glob>", ...]` plus `[narrow] <step> = "<why the step cannot read the files it drops>"` in {FILE}. '
    "Narrowing can skip a change that breaks the step, so say what makes it safe; to only add files, drop the [narrow] entry"
)


WIDE_KINDS = {
    "change-set": "its input is the change set itself (a spell check, a secret scan over commits)",
    "self-keyed": "it keys its own inputs finer than the engine can (test units hash what each reaches)",
    "reads-everything": "its answer depends on the whole tree (the blueprint audit, the profile a render is made from)",
    "outside-files": "its answer depends on something outside the tree (git tags, a database, a network service)",
}


def wide_inputs(ctx: Context) -> Finding:
    if (blind := gate_unreadable.unreadable(ctx, "which steps run on any change")) is not None:
        return blind
    gate = gate_graph.load(ctx)
    file = own_file(ctx)
    text = ctx.read(file)
    if gate is None or not gate.stepped or text is None:
        return not_applicable("no declared step inputs to judge")
    table = tomllib.loads(text)
    wide = [step for step in gate.stepped if isinstance(table.get(step), list) and "*" in table[step]]
    given = table.get("wide")
    reasons: dict[str, object] = given if isinstance(given, dict) else {}
    unreasoned = [step for step in wide if not _has_kind(reasons.get(step))]
    stale = [step for step in reasons if step not in wide]
    if unreasoned:
        return failing(f"{', '.join(unreasoned)} run on any change and say no reason in [wide] ({file})", _WIDE_REMEDY)
    if stale:
        return failing(
            f"[wide] in {file} names {', '.join(stale)}, which no longer declares `*`",
            f"delete the stale [wide] entries ({', '.join(stale)})",
        )
    return passing(f"{len(wide)} steps run on any change, each with its reason" if wide else "no step runs on any change")


def _has_kind(reason: object) -> bool:
    return isinstance(reason, str) and any(
        reason.startswith(f"{kind}: ") and not _trivial(reason.removeprefix(f"{kind}: ")) for kind in WIDE_KINDS
    )


_WIDE_REMEDY = (
    f'narrow the step to the files it reads, or add `[wide]` to {FILE} with `<step> = "<kind>: <why>"`; kinds: '
    + "; ".join(f"{kind} ({meaning})" for kind, meaning in WIDE_KINDS.items())
    + ". When unsure what a tool reads (config discovery, lockfiles), keep `*`: an under-declared step skips a change that breaks it"
)
