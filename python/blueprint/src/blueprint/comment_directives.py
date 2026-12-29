from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.model_walk import as_strs, toml_table

if TYPE_CHECKING:
    from collections.abc import Sequence

    from blueprint.marker_entry import MarkerEntry


class Rules:
    def __init__(self) -> None:
        data = tomllib.loads(Path(__file__).with_name("comment_rules.toml").read_text(encoding="utf-8"))
        suffixes, shebangs = toml_table(data, "suffixes"), toml_table(data, "shebangs")
        self.suffixes: dict[str, str] = {suffix: language for language, found in suffixes.items() for suffix in as_strs(found)}
        self.shebangs = tuple((re.compile(str(pattern).encode()), language) for language, pattern in shebangs.items())
        self.directives = tuple(map(re.compile, as_strs(toml_table(data, "directives").get("bare"))))


RULES = Rules()
_NAME = re.compile(r"[A-Za-z][\w-]*:( [A-Za-z][\w-]*){0,2}")
_WORD = re.compile(r"[\w-]+")
_IDENTIFIER = r"[A-Za-z_][\w.]*"


def _marker_pattern(marker: MarkerEntry) -> re.Pattern[str]:
    if not _NAME.fullmatch(marker.name) or not all(map(_WORD.fullmatch, marker.values)):
        message = (
            f'[[marker]] name = "{marker.name}": a name is `tool:` with up to two words after it, and each of `values` is one word, '
            "so that a marker cannot hold a sentence"
        )
        raise ValueError(message)
    tool, _, words = marker.name.partition(":")
    head = r"#\s*" + r"\s*".join([f"{re.escape(tool)}:", *map(re.escape, words.split())])
    if marker.values:
        return re.compile(rf"{head}\s*(?:{'|'.join(map(re.escape, marker.values))})(?![\w-])")
    if marker.names:
        return re.compile(rf"{head}\s+{_IDENTIFIER}(?:\s*,\s*{_IDENTIFIER})*(?![\w.])")
    return re.compile(rf"{head}(?![\w-])")


def markers(repo: Path) -> tuple[re.Pattern[str], ...]:
    return tuple(map(_marker_pattern, config.state(repo)[0].markers))


def bare(comment: str, patterns: Sequence[re.Pattern[str]] = RULES.directives) -> str | None:
    kept: list[str] = []
    at = 0
    while at < len(comment):
        match = next((m for p in patterns if (m := p.match(comment, at))), None)
        if match is None:
            later = [m for p in patterns if (m := p.search(comment, at))]
            found = min(later, key=re.Match.start, default=None)
            if found is None or not kept:
                break
            match = found
        kept.append(match.group(0))
        at = match.end()
    return "  ".join(kept) or None


def whole(comment: str, patterns: Sequence[re.Pattern[str]]) -> bool:
    rest = comment.strip()
    while rest:
        match = next((m for p in patterns if (m := p.match(rest))), None)
        if match is None:
            return False
        rest = rest[match.end() :].lstrip()
    return True
