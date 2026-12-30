from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import comment_ban

if TYPE_CHECKING:
    from collections.abc import Sequence

    from blueprint.comment_ban import Hit

RULES = Path(__file__).resolve().parent


def scan(repo: Path, files: Sequence[str]) -> list[Hit]:
    if not files:
        return []
    configured = RULES / "sgconfig.yml"
    marked = {
        path: ("Tsx" if Path(path).suffix in {".tsx", ".jsx"} else "TypeScript")
        for path in files
        if b"ast-grep-ignore" in (repo / path).read_bytes()
    }
    if not marked:
        return comment_ban.scan_rules(repo, files, configured)
    comments: dict[str, list[Hit]] = {}
    for hit in comment_ban.silenced(repo, configured, marked):
        comments.setdefault(hit.path, []).append(hit)
    with tempfile.TemporaryDirectory(prefix="design-rules-") as tmp:
        copied = Path(tmp)
        for path in files:
            data = (repo / path).read_bytes()
            for hit in sorted(comments.get(path, ()), key=lambda h: h.start, reverse=True):
                data = data[: hit.start] + data[hit.start : hit.end].replace(b"ast-grep-ignore", b"ast_grep_ignore") + data[hit.end :]
            target = copied / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return comment_ban.scan_rules(copied, files, configured)
