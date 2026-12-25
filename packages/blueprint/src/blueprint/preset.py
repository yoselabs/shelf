"""Guard: a repo's Python linters stand on the shelf's rule floor, at the floor's versions and size caps.

The rules are `blueprint.floor`'s: a repo extends the rendered base files and may only add to them, so nothing here compares rule
lists and nothing is declared away (`[tool.shelf-preset]` is gone). What is left beside the settings: the ruff and pyrefly versions
both `uv.lock` files hold (the base pins ruff itself; pyrefly has no pin of its own) and the shared `[tool.shelf-size]` caps.

The reference is `preset.toml` beside this file: a snapshot of the shelf's own versions and caps, so a consumer needs no shelf clone.
The shelf regenerates it with `tools/preset_refresh/preset_refresh.py` (not shipped) and a test fails when it is stale.

Exit codes: 0 on the floor · 1 below it · 2 could not check (unreadable reference or config). A check that cannot run is never a pass.
"""

from __future__ import annotations

import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from blueprint import code_files, floor
from blueprint.model import toml_table
from blueprint.model_walk import python_folder
from blueprint.tools import uv as uv_tool

REFERENCE = Path(__file__).resolve().parent / "preset.toml"

# The linters whose version is part of the rule set: one config under two ruff versions is two rule sets.
_LINTERS = ("ruff", "pyrefly")


def _load(path: Path) -> dict[str, object]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def _locked_linters(repo: Path) -> dict[str, str]:
    """name -> version of each linter in the repo's uv.lock; empty when there is no lock."""
    path = repo / uv_tool.LOCK
    if not path.is_file():
        return {}
    packages = tomllib.loads(path.read_text()).get("package", [])
    return {str(p["name"]): str(p.get("version", "")) for p in packages if p.get("name") in _LINTERS}


def snapshot(shelf: Path) -> dict[str, object]:
    """What a consumer is compared against, read from the shelf's own files."""
    config = _load(shelf / "pyproject.toml")
    return {"linters": _locked_linters(shelf), "shelf-size": toml_table(config, "tool", "shelf-size")}


def toml_value(item: object) -> str:
    if isinstance(item, list):
        return "[" + ", ".join(toml_value(v) for v in item) + "]"
    if isinstance(item, bool):
        return "true" if item else "false"
    if isinstance(item, int):
        return str(item)
    return '"' + str(item).replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(snap: dict[str, object]) -> str:
    """The snapshot as TOML text: plain, so any reader of it (a Rust blueprint included) needs no Python."""
    lines = ["# The shelf's linter preset, derived from its own files. Never hand-edit.", ""]
    lines += [f"{key} = {toml_value(val)}" for key, val in snap.items() if not isinstance(val, dict)]
    for key, val in snap.items():
        if isinstance(val, dict):
            lines += ["", f"[{key}]", *(f"{name} = {toml_value(item)}" for name, item in sorted(val.items()))]
    return "\n".join(lines) + "\n"


def is_shelf(repo: Path) -> bool:
    """The repo that owns the snapshot (it holds `preset.toml` in its blueprint package): it IS the preset, so it compares to nothing."""
    return (repo / "packages" / "blueprint" / "src" / "blueprint" / REFERENCE.name).is_file()


def size_drift(reference: dict[str, object], consumer: dict[str, object]) -> list[str]:
    """Size caps are a shared contract, with no exception declarations."""
    expected = toml_table(reference, "tool", "shelf-size")
    actual = toml_table(consumer, "tool", "shelf-size")
    return [] if expected == actual else [f"  shelf-size: expected {expected!r}, got {actual!r}"]


def _version_drift(reference: dict[str, str], repo: Path) -> list[str]:
    """Each linter both hold at different versions."""
    theirs = _locked_linters(repo)
    return [
        f"  linter-versions: {name} {theirs[name]} here, {reference[name]} in the shelf (the same config, other rules)"
        for name in _LINTERS
        if name in reference and name in theirs and reference[name] != theirs[name]
    ]


def check(repo: Path, reference_file: Path | None = None) -> int:
    """Judge `repo` against the floor; the exit code of `blueprint gate preset`."""
    root = repo
    folder = repo / (python_folder(repo) or ".")  # the Python stack's folder (ADR 0034): its pyproject.toml and uv.lock
    if not code_files.listed(root, code_files.PYTHON):
        sys.stdout.write("rule-floor: no Python code, nothing to judge\n")
        return 0
    if not (folder / "pyproject.toml").is_file():
        sys.stderr.write(f"rule-floor: no pyproject.toml at {folder} -- CANNOT VERIFY, not a pass\n")
        return 2
    try:
        consumer = _load(folder / "pyproject.toml")
        reference = _load(reference_file or REFERENCE)
        findings = [f"  {line}" for line in floor.problems(root, datetime.now(UTC).astimezone().date())]
        findings += _version_drift({k: str(v) for k, v in toml_table(reference, "linters").items()}, folder)
        findings += size_drift({"tool": {"shelf-size": toml_table(reference, "shelf-size")}}, consumer)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"rule-floor: unreadable config or reference ({exc}) -- CANNOT VERIFY, not a pass\n")
        return 2
    if not findings:
        sys.stdout.write(f"rule-floor: {root.name} stands on the floor\n")
        return 0
    sys.stderr.write(f"rule-floor: {len(findings)} way(s) below the floor:\n")
    sys.stderr.write("".join(f"{line}\n" for line in findings))
    return 1
