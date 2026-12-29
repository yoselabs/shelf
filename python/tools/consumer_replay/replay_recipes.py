from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

SCOPED = {"deps-all": "deps", "typecheck-all": "typecheck"}
REWRITES = {
    "secrets-all": ("secrets", "blueprint.secret_scan range", "blueprint.secret_scan full"),
    "size-all": ("size", "-m blueprint.size", "-m blueprint.size"),
    "test-all": ("test", 'blueprint gate test -- "$@"', "blueprint gate test-all"),
}


def block(text: str, name: str) -> tuple[str, str] | None:
    match = re.search(rf"((?:^\[[^\n]+\]\n)*)^{re.escape(name)}[^\n:]*:\n((?:[ \t]+[^\n]*\n?)+)", text, re.MULTILINE)
    return (match[1], match[2]) if match else None


def additions(text: str, names: Sequence[str], tree: Path) -> str:
    found: list[str] = []
    for name in names:
        if "::" in name:
            continue
        existing = block(text, name)
        if existing:
            attributes, body = existing
            if "justfile_directory()" in body:
                found.append(f"{attributes}{name}:\n{anchor(body, tree)}")
        elif name in SCOPED:
            original = SCOPED[name]
            if re.search(rf"^{original} scope=", text, re.MULTILINE):
                found.append(f'{name}: ({original} "all")\n    @:\n')
        elif name in REWRITES:
            found.append(rewritten(text, name, tree))
    return "\n".join(found)


def rewritten(text: str, name: str, tree: Path) -> str:
    original, before, after = REWRITES[name]
    source = block(text, original)
    if source is None or before not in source[1]:
        return ""
    attributes, body = source
    body = body.replace(before, after)
    if name == "size-all":
        body = body.rstrip() + " --all\n"
    return f"{attributes}{name}:\n{anchor(body, tree)}"


def anchor(body: str, tree: Path) -> str:
    return re.sub(r"{{\s*justfile_directory\(\)\s*}}", shlex.quote(str(tree)), body)


def runner(path: Path, overlay: Path, tree: Path) -> None:
    command = f'exec just --justfile {shlex.quote(str(overlay))} --working-directory {shlex.quote(str(tree))} "$@"'
    path.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
    path.chmod(0o700)
