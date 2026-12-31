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

_LINTERS = ("ruff", "pyrefly")


def _load(path: Path) -> dict[str, object]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def _locked_linters(repo: Path) -> dict[str, str]:
    path = repo / uv_tool.LOCK
    if not path.is_file():
        return {}
    packages = tomllib.loads(path.read_text()).get("package", [])
    return {str(p["name"]): str(p.get("version", "")) for p in packages if p.get("name") in _LINTERS}


def snapshot(shelf: Path) -> dict[str, object]:
    folder = shelf / (python_folder(shelf) or ".")
    config = _load(folder / "pyproject.toml")
    return {"linters": _locked_linters(folder), "shelf-size": toml_table(config, "tool", "shelf-size")}


def toml_value(item: object) -> str:
    if isinstance(item, list):
        return "[" + ", ".join(toml_value(v) for v in item) + "]"
    if isinstance(item, bool):
        return "true" if item else "false"
    if isinstance(item, int):
        return str(item)
    return '"' + str(item).replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(snap: dict[str, object]) -> str:
    lines = ["# The shelf's linter preset, derived from its own files. Never hand-edit.", ""]
    lines += [f"{key} = {toml_value(val)}" for key, val in snap.items() if not isinstance(val, dict)]
    for key, val in snap.items():
        if isinstance(val, dict):
            lines += ["", f"[{key}]", *(f"{name} = {toml_value(item)}" for name, item in sorted(val.items()))]
    return "\n".join(lines) + "\n"


def is_shelf(repo: Path) -> bool:
    return any((repo / base / "blueprint" / "src" / "blueprint" / REFERENCE.name).is_file() for base in ("packages", "python", "."))


def size_drift(reference: dict[str, object], consumer: dict[str, object]) -> list[str]:
    expected = toml_table(reference, "tool", "shelf-size")
    actual = toml_table(consumer, "tool", "shelf-size")
    return [] if expected == actual else [f"  shelf-size: expected {expected!r}, got {actual!r}"]


def _version_drift(reference: dict[str, str], repo: Path) -> list[str]:
    theirs = _locked_linters(repo)
    return [
        f"  linter-versions: {name} {theirs[name]} here, {reference[name]} in the shelf (the same config, other rules)"
        for name in _LINTERS
        if name in reference and name in theirs and reference[name] != theirs[name]
    ]


def _python_drift(folder: Path, reference_file: Path) -> list[str]:
    consumer = _load(folder / "pyproject.toml")
    reference = _load(reference_file)
    versions = _version_drift({k: str(v) for k, v in toml_table(reference, "linters").items()}, folder)
    return versions + size_drift({"tool": {"shelf-size": toml_table(reference, "shelf-size")}}, consumer)


def _unreadable(exc: Exception) -> int:
    sys.stderr.write(f"rule-floor: unreadable config or reference ({exc}) -- CANNOT VERIFY, not a pass\n")
    return 2


def check(repo: Path, reference_file: Path | None = None) -> int:
    root = repo
    folder = repo / (python_folder(repo) or ".")
    try:
        python = bool(code_files.listed(root, code_files.PYTHON))
    except (ValueError, OSError) as exc:
        return _unreadable(exc)
    if python and not (folder / "pyproject.toml").is_file():
        sys.stderr.write(f"rule-floor: no pyproject.toml at {folder} -- CANNOT VERIFY, not a pass\n")
        return 2
    try:
        findings = [f"  {line}" for line in floor.problems(root, datetime.now(UTC).astimezone().date())]
        if python:
            findings += _python_drift(folder, reference_file or REFERENCE)
    except (ValueError, OSError) as exc:
        return _unreadable(exc)
    if not findings:
        sys.stdout.write(f"rule-floor: {root.name} stands on the floor\n")
        return 0
    sys.stderr.write(f"rule-floor: {len(findings)} way(s) below the floor:\n")
    sys.stderr.write("".join(f"{line}\n" for line in findings))
    return 1
