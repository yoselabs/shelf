"""Draft one import-linter `protected` contract per folder of a package: private modules are importable only from inside their folder.

A folder is a slice; its `api` module (and its `__init__`) is the public door. The contracts live in a managed region of the
import-linter config, so a human's prose and the reviewed `ignore_imports` of an existing contract survive a re-generation, and
generation never invents an exception from the source's imports.
"""

from __future__ import annotations

from configparser import ConfigParser
from typing import TYPE_CHECKING

from managed_region import replace_region_strict

if TYPE_CHECKING:
    from pathlib import Path

START = "# BEGIN GENERATED FOLDER CONTRACTS"
END = "# END GENERATED FOLDER CONTRACTS"
SECTION_PREFIX = "importlinter:contract:"
DOOR = "api"
MAX_DEPTH = 2


def _modules(root: Path, source: str, package: str) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for path in sorted((root / source / package).rglob("*.py")):
        parts = path.relative_to(root / source).with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


def _slices(root: Path, source: str, package: str, files: dict[str, Path], max_depth: int) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for module, path in files.items():
        folder = path.parent.relative_to(root / source / package)
        if not folder.parts:
            continue
        if len(folder.parts) > max_depth:
            message = f"Slice exceeds {max_depth} folder levels: {folder}"
            raise ValueError(message)
        owners.setdefault(".".join((package, *folder.parts)), []).append(module)
    return owners


def _listed(values: list[str]) -> str:
    return "\n" + "\n".join(f"    {value}" for value in sorted(values))


def _slice_contract(owner: str, private: list[str], owned: list[str], previous: ConfigParser) -> str:
    heading = f"{SECTION_PREFIX}slice-{owner}"
    lines = [
        f"[{heading}]",
        f"name = Private modules belong to {owner}; {DOOR}.py is its public door",
        "type = protected",
        f"protected_modules ={_listed(private)}",
        f"allowed_importers ={_listed(owned)}",
        "as_packages = False",
        "unmatched_ignore_imports_alerting = error",
    ]
    if previous.has_option(heading, "ignore_imports"):
        lines.append("ignore_imports =")
        lines.extend(f"    {edge.strip()}" for edge in previous[heading]["ignore_imports"].splitlines() if edge.strip())
    return "\n".join(lines)


def slice_contracts(root: Path, package: str, config_text: str, *, source: str = "src", max_depth: int = MAX_DEPTH) -> str:
    """`config_text` with its generated region rewritten to one contract per folder of `package` (found at `root/source/package`).

    A folder with no private module gets none. A folder deeper than `max_depth` levels raises `ValueError`: it needs a layout
    decision, not a contract. Text outside the markers is byte-for-byte unchanged; with no markers yet the region is appended.
    """
    previous = ConfigParser(interpolation=None)
    previous.read_string(config_text)
    files = _modules(root, source, package)
    sections = []
    for owner, owned in sorted(_slices(root, source, package, files, max_depth).items()):
        private = [module for module in owned if module != owner and files[module].name != f"{DOOR}.py"]
        if private:
            sections.append(_slice_contract(owner, private, owned, previous))
    region = "\n" + "\n\n".join(sections) + "\n"
    return replace_region_strict(config_text, region, start_marker=START, end_marker=END)
