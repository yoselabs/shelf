"""Which linter rules a comment silences: one name per code, so a record of one rule never covers another.

A bare form (`noqa` with no code) is a rule of its own, and so is each file-wide form (`file-noqa`, `file-type-ignore`, ...).
The spellings were probed against ruff 0.17, pyrefly 1.5 and shellcheck 0.11; a comment is split on `#`, as those tools do.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.tools.comments import CODE, HASH, PYTHON

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from blueprint.tools.comments import Comment

# A cheap superset of everything below, in the syntax of `git grep -E -i`: the files worth parsing.
CANDIDATES = (
    r"noqa|type[[:space:]]*:[[:space:]]*ignore|pyrefly|pyright|pyre-|zuban|ty[[:space:]]*:|mypy[[:space:]]*:|no_type_check"
    r"|fmt[[:space:]]*:|yapf|isort|pragma|biome-ignore|@ts-|eslint-disable|shellcheck|gitleaks:allow|codespell:ignore"
    r"|deptry|ruff[[:space:]]*:"
)

_END = r"(?=$|[\s:,])"
_LINTER_CODE = r"[A-Z]+[0-9]+"
_NOQA = re.compile(rf"(?i:noqa){_END}(?:\s*:\s*(?P<codes>{_LINTER_CODE}(?:[,\s]+{_LINTER_CODE})*))?")
_FILE_NOQA = re.compile(rf"(?i:(?:ruff|flake8)\s*:\s*noqa){_END}(?:\s*:\s*(?P<codes>{_LINTER_CODE}(?:[,\s]+{_LINTER_CODE})*))?")
_RUFF = re.compile(r"ruff\s*:\s*(?P<form>ignore|file-ignore|disable)\s*\[(?P<codes>[^\]]*)\]")
_TYPE = re.compile(r"(?i)type\s*:\s*ignore(?![\w-])(?:\s*\[(?P<codes>[^\]]*)\])?")
_CHECKER = re.compile(r"(?i)(?P<tool>pyrefly|pyright|zuban|ty|mypy)\s*:\s*ignore(?P<whole>-errors)?(?![\w-])(?:\s*\[(?P<codes>[^\]]*)\])?")
_PYRE = re.compile(r"pyre-(?P<form>ignore|fixme)(?![\w-])(?:\s*\[(?P<codes>[^\]]*)\])?")
_CHECKER_CONFIG = re.compile(r"(?P<tool>pyright|mypy)\s*:\s*(?:basic|off|strict\s*=\s*false|report\w+\s*=|disable-error-code)")
_FORMAT = re.compile(r"(?P<tool>fmt|yapf)\s*:\s*(?P<form>off|skip|disable)(?![\w-])")
_ISORT = re.compile(r"(?:ruff\s*:\s*)?isort\s*:\s*(?P<form>skip_file|skip|off)(?![\w-])")
_COVER = re.compile(r"(?i)pragma[:\s]\s*no\s*(?P<form>cover|branch)")
_DEPTRY = re.compile(r"deptry\s*:\s*ignore(?![\w-])(?:\s*\[(?P<codes>[^\]]*)\])?")
_SHELLCHECK = re.compile(r"shellcheck\s(?:.*?\s)?disable=(?P<codes>[\w,-]+)")
_BIOME = re.compile(r"(?P<form>biome-ignore(?:-all|-start)?)(?![\w-])(?:\s+(?P<codes>[\w/]+))?")
_TS = re.compile(r"@ts-(?P<form>ignore|expect-error|nocheck)(?![\w-])")
_ESLINT = re.compile(r"eslint-disable(?:-next-line|-line)?(?![\w-])(?P<codes>(?:\s+(?!--)[@\w/-]+,?)*)")
_GITLEAKS = re.compile(r"gitleaks:allow")
_CODESPELL = re.compile(r"codespell:ignore(?![\w-])(?:[ \t]+(?P<codes>[\w'-]+(?:\s*,\s*[\w'-]+)*))?")


def _per_code(name: str, codes: str | None) -> list[str]:
    """`name:CODE` per code, or the bare `name`."""
    found = [c for c in re.split(r"[,\s]+", codes or "") if c]
    return [f"{name}:{code}" for code in found] or [name]


def _python_rules(segment: str) -> Iterator[str]:
    """The silencers one `#` segment of a Python comment holds."""
    if found := _FILE_NOQA.match(segment):
        yield from _per_code("file-noqa", found["codes"])
    elif found := _NOQA.match(segment):
        yield from _per_code("noqa", found["codes"])
    elif found := _RUFF.match(segment):
        yield from _per_code(f"ruff-{found['form']}", found["codes"])
    elif found := _TYPE.match(segment):
        yield from _per_code("type-ignore", found["codes"])
    elif found := _CHECKER.match(segment):
        yield from _per_code(f"{found['tool'].lower()}-ignore{found['whole'] or ''}", found["codes"])
    elif found := _PYRE.match(segment):
        yield from _per_code(f"pyre-{found['form']}", found["codes"])
    elif found := _CHECKER_CONFIG.match(segment):
        yield f"{found['tool']}-config"
    elif found := _FORMAT.match(segment):
        yield f"{found['tool']}-{found['form']}"
    elif found := _ISORT.match(segment):
        yield f"isort-{found['form']}"
    elif found := _COVER.match(segment):
        yield f"no-{found['form'].lower()}"
    elif found := _DEPTRY.match(segment):
        yield from _per_code("deptry-ignore", found["codes"])


def _c_like(text: str) -> Iterator[str]:
    segment = text.lstrip(" \t*/!{")
    if found := _BIOME.match(segment):
        yield from _per_code(found["form"], found["codes"])
    elif found := _TS.match(segment):
        yield f"ts-{found['form']}"
    elif found := _ESLINT.match(segment):
        yield from _per_code("eslint-disable", found["codes"])


def _of(comment: Comment) -> Iterator[str]:
    if comment.family == CODE:
        yield "no-type-check"
        return
    # gitleaks and codespell honour their marker anywhere in a line, in every language.
    yield from (name for _ in _GITLEAKS.finditer(comment.text) for name in ["gitleaks-allow"])
    for found in _CODESPELL.finditer(comment.text):
        yield from _per_code("codespell-ignore", found["codes"])
    segments = [s.strip() for s in comment.text.split("#")]
    if comment.family == PYTHON:
        for segment in segments:
            for rule in _python_rules(segment):
                # A type ignore above the first code silences the whole file.
                yield f"file-{rule}" if comment.leading and rule.startswith("type-ignore") else rule
    elif comment.family == HASH:
        for segment in segments:
            if found := _SHELLCHECK.match(segment):
                yield from _per_code("shellcheck", found["codes"])
    else:
        yield from _c_like(comment.text)


def rules(comments: Iterable[Comment]) -> list[str]:
    """One entry per silenced rule per comment; a comment naming two codes gives two."""
    return [rule for comment in comments for rule in _of(comment)]
