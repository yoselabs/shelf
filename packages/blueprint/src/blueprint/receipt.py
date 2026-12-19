"""The receipt of `blueprint apply` (shelf-nbmm.172): what blueprint wrote, kept outside the files it wrote.

A marker inside a file relabels its lines and cannot live in JSON or TOML, so the record is a file of its own beside the state file:
one line per written file with its content sha256, the row (or stage) that wrote it and the blueprint version. With it a file is told
`current` (its bytes are what blueprint would write now), `stale` (blueprint wrote it, a newer standard would write something else),
`edited` (the owner changed what blueprint wrote) or `deleted`, with no marker in the file.

`write` is `created` when the file was new and `merged` when blueprint edited a file the repo already had (settings.json, the AGENTS.md
block): a merged file holds the owner's lines too, so its lines are never counted as generated.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

FILE = ".config/blueprint.receipt.toml"
CREATED = "created"
MERGED = "merged"
_HEADER = "# What `blueprint apply` wrote: path, sha256, row, version. Derived: never edit; commit it.\n[files]\n"

Standing = Literal["current", "stale", "edited", "deleted"]


@dataclass(frozen=True)
class Entry:
    """One written file."""

    path: str
    sha256: str
    row: str
    version: str
    write: str = CREATED


def digest(repo: Path, rel: str) -> str | None:
    """sha256 of the file's bytes; None when it is absent or not a plain file."""
    path = repo / rel
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text(entries: Iterable[Entry]) -> str:
    """The receipt as written: sorted by path, one entry per line, so a second apply is byte-identical and a diff is one line."""
    lines = [
        f"{json.dumps(e.path)} = "
        f"{{ sha256 = {json.dumps(e.sha256)}, row = {json.dumps(e.row)}, "
        f"version = {json.dumps(e.version)}, write = {json.dumps(e.write)} }}\n"
        for e in sorted(entries, key=lambda e: e.path)
    ]
    return _HEADER + "".join(lines) if lines else ""


def load(repo: Path) -> dict[str, Entry]:
    """The recorded entries by path; none when the repo has no receipt. A receipt that does not parse raises (the owner edited it)."""
    path = repo / FILE
    if not path.is_file():
        return {}
    files = tomllib.loads(path.read_text(encoding="utf-8")).get("files", {})
    return {
        rel: Entry(rel, str(row["sha256"]), str(row["row"]), str(row["version"]), str(row.get("write", CREATED)))
        for rel, row in files.items()
    }


def classify(repo: Path, fresh: Mapping[str, str]) -> dict[str, Standing]:
    """Each recorded file against its receipt hash and `fresh`, the sha256 a render would write now (a path missing from `fresh`
    is one a render would write as recorded)."""
    found: dict[str, Standing] = {}
    for rel, entry in load(repo).items():
        now = digest(repo, rel)
        if now is None:
            found[rel] = "deleted"
        elif now == fresh.get(rel, entry.sha256):
            found[rel] = "current"
        elif now == entry.sha256:
            found[rel] = "stale"
        else:
            found[rel] = "edited"
    return found
