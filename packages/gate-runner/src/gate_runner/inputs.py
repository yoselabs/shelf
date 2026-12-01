"""Which gate steps a change can affect: each step declares the files it reads, a step whose inputs did not change does no work.

Two files, one shape: one key per step (the recipe's name) and a list of globs (fnmatch on the whole path, `*` crosses `/`, as in
`gate_runner.changed`):

    lint = ["*.py", "pyproject.toml"]
    test = ["*"]

`.config/blueprint/step-inputs.toml` (`.blueprint/` while a repo is on an older pin) is the blueprint's DEFAULT for each step it
renders (per stack, rendered with the justfile parts). The
repo's `.config/gate-inputs.toml` (ADR 0035; the root `gate-inputs.toml` is read only when that is absent, for repos on older pins)
holds only its exceptions: a list there WIDENS the step's default (the union); a step the blueprint knows
nothing about (a repo's own) declares its inputs there. A repo may NARROW a step only with a reason, `[narrow] step = "why"`: then
its own list replaces the default (the audit fails a `[narrow]` entry with no reason).

A step with no default and no entry always runs (it declared nothing, so it may read anything). A step is skipped only when a
RECEIPT says it passed on its current inputs: after a step passes, the gate records `(step, blob ids of the files its globs match, blob
ids of the gate's own files: `justfile`, `.config/blueprint/*`, both toml files)` in the receipts file of the git directory
(`gate-receipts.json`,
name `step-<step>`). Any change to a step's inputs or to the gate's definition is a different key, so the step runs; so does a step whose
inputs never passed, even when nothing changed since the base (the base may never have been gated). `--all` (`check-all`) ignores
receipts. A failed, stopped or interrupted step records nothing, nor one that judged nothing, nor any when a file changed during the run.
The ids come from git (a temp index, as `gate_runner.state` does): no file is read. A step skipped here is never started.
"""

from __future__ import annotations

import fnmatch
import tomllib
from typing import TYPE_CHECKING

from gate_runner import changed
from gate_runner.receipts import key
from gate_runner.state import working_files

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from gate_runner.receipts import Receipts

FILE = ".config/gate-inputs.toml"
ROOT_FILE = "gate-inputs.toml"  # read second, only while repos on older pins move to FILE
DEFAULTS = ".config/blueprint/step-inputs.toml"
LEGACY_DEFAULTS = ".blueprint/step-inputs.toml"  # read third, only while repos on older pins move
# The gate's own definition: a change to it can change what any step does, so every step runs.
SHORT = 8  # hex digits of a receipt key shown in a skip line
DEFINITION = (FILE, ROOT_FILE, DEFAULTS, LEGACY_DEFAULTS, "justfile", "Justfile", ".config/blueprint/*", ".blueprint/*")


def _load(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def defaults_path(repo: Path) -> Path:
    """The blueprint's defaults file: the new place first, the old one when only that exists."""
    new = repo / DEFAULTS
    return new if new.is_file() or not (repo / LEGACY_DEFAULTS).is_file() else repo / LEGACY_DEFAULTS


def always_steps(repo: Path) -> list[str]:
    """The steps whose reason (`[wide]`, either file) says they read what the tree does not hold: `change-set` (the commits since the base)
    or `outside-files` (a database, a tool version, a daemon). A green tree record proves nothing about them (shelf-duib)."""
    names: dict[str, None] = {}
    for path in (defaults_path(repo), repo / own_file(repo)):
        wide = _load(path).get("wide")
        if isinstance(wide, dict):
            names.update({str(n): None for n, why in wide.items() if str(why).startswith(("change-set", "outside-files"))})
    return list(names)


def _lists(data: dict[str, object]) -> dict[str, list[str]]:
    return {name: [str(g) for g in globs] for name, globs in data.items() if isinstance(globs, list)}


def own_file(repo: Path) -> str:
    """The repo-relative name of the declaration file actually read: `.config/` first, the root one second, `FILE` when neither exists."""
    return ROOT_FILE if not (repo / FILE).is_file() and (repo / ROOT_FILE).is_file() else FILE


def declared(repo: Path) -> dict[str, list[str]]:
    """Step name -> globs: the blueprint's defaults widened by the repo's list; a `[narrow]`ed step takes the repo's list alone."""
    effective = _lists(_load(defaults_path(repo)))
    own = _load(repo / own_file(repo))
    narrowed = own.get("narrow")
    narrow = set(narrowed) if isinstance(narrowed, dict) else set()
    for name, globs in _lists(own).items():
        base = [] if name in narrow else effective.get(name, [])
        effective[name] = [*base, *(g for g in globs if g not in base)]
    return effective


def heavy(repo: Path) -> set[str]:
    """The steps that take a slot of the `heavy` lease (see `gate_lease.heavy_slot`): the keys of the `[heavy]` table (`step = "why"`)
    in the blueprint defaults and in the repo's own file, joined. The others run free."""
    names: set[str] = set()
    for path in (defaults_path(repo), repo / own_file(repo)):
        table = _load(path).get("heavy")
        if isinstance(table, dict):
            names.update(table)
    return names


def _globs(globs: Sequence[str]) -> str:
    """The globs a reason names: the first three, then an ellipsis."""
    return " ".join(globs[:3]) + (" …" if len(globs) > 3 else "")


def files_of(repo: Path, env: Mapping[str, str]) -> dict[str, str] | None:
    """Path -> blob id of every file the gate could judge (see `state.working_files`); None when git cannot say."""
    return working_files(repo, env)


def _matching(files: Mapping[str, str], globs: Sequence[str]) -> list[list[str]]:
    return [[path, blob] for path, blob in sorted(files.items()) if any(fnmatch.fnmatchcase(path, g) for g in globs)]


def step_keys(repo: Path, names: Sequence[str], files: Mapping[str, str]) -> dict[str, str]:
    """Step -> receipt key for each of `names` that declares inputs: the step, its inputs' blob ids and the gate definition's.

    The key says exactly which content the step judges, so a receipt under it proves a pass on that content."""
    wanted = declared(repo)
    definition = _matching(files, DEFINITION)
    return {name: key(step=name, inputs=_matching(files, wanted[name]), definition=definition) for name in names if name in wanted}


def receipt_name(step: str) -> str:
    return f"step-{step}"


def explain(
    repo: Path, names: Sequence[str], receipts: Receipts | None, files: Mapping[str, str] | None
) -> tuple[dict[str, str], dict[str, str]]:
    """`(skips, runs)`: the steps among `names` not to start, each with the `skipped NAME: receipt HASH` line to print, and the others
    each with a one-line reason they run (`run test: no receipt for 1a2b3c4d`).

    A step is skipped only when a receipt says it passed on its current inputs and it reads only the tree (not `always_steps`);
    a step that never did runs, whatever changed since the base.
    A step declaring nothing, a tree git cannot read and a missing receipts file all run.
    """
    wanted = declared(repo)
    runs = {name: f"run {name}: declares no inputs" for name in names if name not in wanted}
    if len(runs) == len(names):
        return {}, runs  # nothing declared: ask git nothing
    if files is None or receipts is None:
        return {}, {name: runs.get(name, f"run {name}: tree unknown") for name in names}
    keys = step_keys(repo, names, files)
    always = set(always_steps(repo))  # they read the commits or things outside the tree: a same-tree receipt proves nothing (shelf-6jir)
    skips: dict[str, str] = {}
    for name, found in keys.items():
        if name in always:
            runs[name] = f"run {name}: reads more than the tree"
        elif receipts.has(receipt_name(name), found):
            skips[name] = f"{changed.SKIPPED_PREFIX}{name}: receipt {found[:SHORT]}"
        else:
            runs[name] = f"run {name}: no receipt for {found[:SHORT]}"
    return skips, {name: runs[name] for name in names if name in runs}


def unaffected(repo: Path, names: Sequence[str], receipts: Receipts | None, files: Mapping[str, str] | None) -> dict[str, str]:
    """The steps among `names` with a receipt for their current inputs, each with the reason to print (`explain`'s skips)."""
    return explain(repo, names, receipts, files)[0]
