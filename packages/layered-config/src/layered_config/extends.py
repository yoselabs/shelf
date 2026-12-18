"""`extends`: a TOML file inherits base files by relative path; tables merge, lists concatenate and dedupe, scalars override."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

MAX_DEPTH = 8
"""Files in one `extends` chain, the first included; a longer chain is refused."""


@dataclass(frozen=True, slots=True)
class ExtendsRefused:
    """Why the chain failed: `toml` for syntax, `extends` for the rest; `detail` names the file chain."""

    kind: str
    detail: str


@dataclass(frozen=True, slots=True)
class Resolved:
    """The merged dotted leaves and the file that set each."""

    leaves: dict[str, object]
    origins: dict[str, Path]


def _leaves(table: Mapping[str, object], prefix: str = "") -> dict[str, object]:
    found: dict[str, object] = {}
    for name, value in table.items():
        path = f"{prefix}{name}"
        found.update(_leaves(value, f"{path}.") if isinstance(value, dict) and value else {path: value})
    return found


def _overlay(into: Resolved, leaves: Mapping[str, object], origin: Path) -> None:
    for key, value in leaves.items():
        before = into.leaves.get(key)
        if isinstance(before, list) and isinstance(value, list):
            value = [*before, *(item for item in value if item not in before)]  # noqa: PLW2901
        # A scalar replacing a table (or the reverse) takes the whole subtree with it.
        for other in [name for name in into.leaves if name.startswith(f"{key}.") or key.startswith(f"{name}.")]:
            del into.leaves[other]
            del into.origins[other]
        into.leaves[key] = value
        into.origins[key] = origin


def _chain(files: list[Path]) -> str:
    return " -> ".join(str(file) for file in files)


def _parse(path: Path, read: Callable[[Path], str], files: list[Path]) -> dict[str, object] | ExtendsRefused:
    try:
        return tomllib.loads(read(path))
    except tomllib.TOMLDecodeError as error:
        return ExtendsRefused("toml", f"{path}: {error}")
    except (OSError, UnicodeDecodeError) as error:
        return ExtendsRefused("extends", f"cannot read {path} ({error.__class__.__name__}) via {_chain(files)}")


def resolve(path: Path, read: Callable[[Path], str], chain: tuple[Path, ...] = ()) -> Resolved | ExtendsRefused:
    """Read `path` and every base it extends (relative to the extending file), merged in order, the file itself last."""
    files = [*chain, path]
    if path in chain:
        return ExtendsRefused("extends", f"cycle: {_chain(files)}")
    if len(files) > MAX_DEPTH:
        return ExtendsRefused("extends", f"chain too deep (over {MAX_DEPTH} files): {_chain(files)}")
    table = _parse(path, read, files)
    if isinstance(table, ExtendsRefused):
        return table
    declared = table.pop("extends", [])
    bases = [declared] if isinstance(declared, str) else declared
    if not isinstance(bases, list) or not all(isinstance(base, str) for base in bases):
        return ExtendsRefused("extends", f"extends must be a path or a list of paths in {path}")
    merged = Resolved({}, {})
    for base in bases:
        found = resolve(path.parent / base, read, (*chain, path))
        if isinstance(found, ExtendsRefused):
            return found
        for key, value in found.leaves.items():
            _overlay(merged, {key: value}, found.origins[key])
    _overlay(merged, _leaves(table), path)
    return merged
