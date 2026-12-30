from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def validate(text: str) -> None:
    if re.search(r"^(?:## unreleased[ \t]*$|[-*] unreleased:)", text, re.MULTILINE | re.IGNORECASE):
        msg = "pending notes belong in changes/<unique-slug>.md, never in CHANGELOG.md"
        raise ValueError(msg)


def collect(package: Path, version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        msg = f"{version!r} is not X.Y.Z"
        raise ValueError(msg)
    log = package / "CHANGELOG.md"
    text = log.read_text(encoding="utf-8") if log.exists() else "# Changelog\n"
    validate(text)
    fragments = sorted((package / "changes").glob("*.md"))
    notes: list[str] = []
    for fragment in fragments:
        note = fragment.read_text(encoding="utf-8").strip()
        if not note:
            msg = f"{fragment}: empty changelog fragment"
            raise ValueError(msg)
        if re.search(r"^#{1,2} ", note, re.MULTILINE):
            msg = f"{fragment}: release headings belong to the collector"
            raise ValueError(msg)
        notes.append(re.sub(r"^([-*]) unreleased:", rf"\1 {version}:", note, flags=re.MULTILINE | re.IGNORECASE))
    heading = re.search(rf"^## {re.escape(version)}[ \t]*$", text, re.MULTILINE)
    if heading and not fragments:
        return
    body = "\n\n".join(notes)
    if heading:
        at = heading.end()
        rendered = text[:at] + "\n\n" + body + "\n\n" + text[at:].lstrip("\n")
    else:
        first = re.search(r"^(?:## |[-*] \d+\.\d+\.\d+:)", text, re.MULTILINE)
        at = first.start() if first else len(text)
        rendered = text[:at].rstrip() + f"\n\n## {version}\n\n" + (body + "\n\n" if body else "") + text[at:]
    log.write_text(rendered.rstrip() + "\n", encoding="utf-8")
    for fragment in fragments:
        fragment.unlink()
