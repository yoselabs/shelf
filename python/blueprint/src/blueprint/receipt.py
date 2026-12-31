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
    path: str
    sha256: str
    row: str
    version: str
    write: str = CREATED


def content_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(repo: Path, rel: str) -> str | None:
    path = repo / rel
    if not path.is_file():
        return None
    return content_digest(path.read_bytes())


def text(entries: Iterable[Entry]) -> str:
    lines = [
        f"{json.dumps(e.path)} = "
        f"{{ sha256 = {json.dumps(e.sha256)}, row = {json.dumps(e.row)}, "
        f"version = {json.dumps(e.version)}, write = {json.dumps(e.write)} }}\n"
        for e in sorted(entries, key=lambda e: e.path)
    ]
    return _HEADER + "".join(lines) if lines else ""


def load(repo: Path) -> dict[str, Entry]:
    path = repo / FILE
    if not path.is_file():
        return {}
    files = tomllib.loads(path.read_text(encoding="utf-8")).get("files", {})
    return {
        rel: Entry(rel, str(row["sha256"]), str(row["row"]), str(row["version"]), str(row.get("write", CREATED)))
        for rel, row in files.items()
    }


def classify(repo: Path, fresh: Mapping[str, str]) -> dict[str, Standing]:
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
