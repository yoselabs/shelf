from __future__ import annotations

import fnmatch
import tomllib
from typing import TYPE_CHECKING

from gate_runner import changed
from gate_runner.receipts import execution_key, key
from gate_runner.state import working_files

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from gate_runner.receipts import Receipts

FILE = ".config/gate-inputs.toml"
ROOT_FILE = "gate-inputs.toml"
DEFAULTS = ".config/blueprint/step-inputs.toml"
LEGACY_DEFAULTS = ".blueprint/step-inputs.toml"
SHORT = 8
DEFINITION = (
    FILE,
    ROOT_FILE,
    DEFAULTS,
    LEGACY_DEFAULTS,
    "justfile",
    "Justfile",
    ".config/blueprint/*",
    ".blueprint/*",
    "*uv.lock",
    "*pyproject.toml",
)


def _load(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def defaults_path(repo: Path) -> Path:
    new = repo / DEFAULTS
    return new if new.is_file() or not (repo / LEGACY_DEFAULTS).is_file() else repo / LEGACY_DEFAULTS


def always_steps(repo: Path) -> list[str]:
    names: dict[str, None] = {}
    for path in (defaults_path(repo), repo / own_file(repo)):
        wide = _load(path).get("wide")
        if isinstance(wide, dict):
            names.update({str(n): None for n, why in wide.items() if str(why).startswith(("change-set", "outside-files"))})
    return list(names)


def _lists(data: dict[str, object]) -> dict[str, list[str]]:
    return {name: [str(g) for g in globs] for name, globs in data.items() if isinstance(globs, list)}


def own_file(repo: Path) -> str:
    return ROOT_FILE if not (repo / FILE).is_file() and (repo / ROOT_FILE).is_file() else FILE


def declared(repo: Path) -> dict[str, list[str]]:
    effective = _lists(_load(defaults_path(repo)))
    own = _load(repo / own_file(repo))
    narrowed = own.get("narrow")
    narrow = set(narrowed) if isinstance(narrowed, dict) else set()
    for name, globs in _lists(own).items():
        base = [] if name in narrow else effective.get(name, [])
        effective[name] = [*base, *(g for g in globs if g not in base)]
    return effective


def heavy(repo: Path) -> set[str]:
    names: set[str] = set()
    for path in (defaults_path(repo), repo / own_file(repo)):
        table = _load(path).get("heavy")
        if isinstance(table, dict):
            names.update(table)
    return names


def _globs(globs: Sequence[str]) -> str:
    return " ".join(globs[:3]) + (" …" if len(globs) > 3 else "")


def files_of(repo: Path, env: Mapping[str, str]) -> dict[str, str] | None:
    return working_files(repo, env)


def _matching(files: Mapping[str, str], globs: Sequence[str]) -> list[list[str]]:
    return [[path, blob] for path, blob in sorted(files.items()) if any(fnmatch.fnmatchcase(path, g) for g in globs)]


def step_keys(repo: Path, names: Sequence[str], files: Mapping[str, str], env: Mapping[str, str] | None = None) -> dict[str, str]:
    wanted = declared(repo)
    definition = _matching(files, DEFINITION)
    execution = execution_key(repo, env or {})
    return {
        name: key(step=name, inputs=_matching(files, wanted[name]), definition=definition, execution=execution)
        for name in names
        if name in wanted
    }


def receipt_name(step: str) -> str:
    return f"step-{step}"


def explain(
    repo: Path, names: Sequence[str], receipts: Receipts | None, files: Mapping[str, str] | None, env: Mapping[str, str] | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    wanted = declared(repo)
    runs = {name: f"run {name}: declares no inputs" for name in names if name not in wanted}
    if len(runs) == len(names):
        return {}, runs
    if files is None or receipts is None:
        return {}, {name: runs.get(name, f"run {name}: tree unknown") for name in names}
    keys = step_keys(repo, names, files, env)
    always = set(always_steps(repo))
    skips: dict[str, str] = {}
    for name, found in keys.items():
        if name in always:
            runs[name] = f"run {name}: reads more than the tree"
        elif receipts.has(receipt_name(name), found):
            skips[name] = f"{changed.SKIPPED_PREFIX}{name}: receipt {found[:SHORT]} from run {receipts.source(receipt_name(name), found)}"
        else:
            runs[name] = f"run {name}: no receipt for {found[:SHORT]}"
    return skips, {name: runs[name] for name in names if name in runs}


def unaffected(repo: Path, names: Sequence[str], receipts: Receipts | None, files: Mapping[str, str] | None) -> dict[str, str]:
    return explain(repo, names, receipts, files)[0]
