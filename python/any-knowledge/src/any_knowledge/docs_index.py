from __future__ import annotations

import re
from typing import TYPE_CHECKING

from any_knowledge import term_table

if TYPE_CHECKING:
    from pathlib import Path

INDEX = "INDEX.md"
CLASSES = ("built", "design", "evidence")
_LINK = re.compile(r"^\[[^\]]*\]\(([^)\s]+)\)$")


def _class_of(cell: str) -> str:
    return next(iter(re.findall(r"[A-Za-z]+", cell)), "").casefold()


def problems(repo: Path, folder: str, classes: tuple[str, ...] = CLASSES) -> list[str]:
    root = repo / folder
    if not root.is_dir():
        return []
    index = root / INDEX
    if not index.is_file():
        return [f"no {folder}/{INDEX}"]
    try:
        found = term_table.tables(index.read_text(encoding="utf-8"), ("Path",))
    except term_table.TableError as error:
        return [f"{folder}/{INDEX}: {error}"]
    rows = [row for table in found for row in table.rows]
    if not rows:
        return [f"{folder}/{INDEX}: no inventory table (header starts with Path)"]
    listed: list[str] = []
    out: list[str] = []
    for row in rows:
        link = _LINK.match(row[0])
        if link is None:
            out.append(f"{folder}/{INDEX}: row {row[0][:60]!r} is not a [path](path) link")
            continue
        listed.append(link.group(1))
        if _class_of(row[-1]) not in classes:
            out.append(f"{folder}/{INDEX}: {link.group(1)} has class {_class_of(row[-1])!r}, not one of {', '.join(classes)}")
    out += [f"{folder}/{INDEX}: {p} is listed twice" for p in sorted({p for p in listed if listed.count(p) > 1})]
    if listed != sorted(listed):
        out.append(f"{folder}/{INDEX}: rows are not sorted by path")
    files = {p.relative_to(root).as_posix() for p in sorted(root.rglob("*")) if p.is_file()}
    out += [f"{folder}/{INDEX}: {p} has no row" for p in sorted(files - set(listed))]
    out += [f"{folder}/{INDEX}: row for {p} but no such file" for p in sorted(set(listed) - files)]
    return out
