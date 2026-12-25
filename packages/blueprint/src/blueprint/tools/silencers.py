from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.tools.comments import CODE, HASH, NO_TYPE_CHECK, PYTHON, RAW

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from blueprint.tools.comments import Comment

CANDIDATES = (
    r"noqa|type[[:space:]]*:[[:space:]]*ignore|pyrefly|pyright|pyre-|zuban|ty[[:space:]]*:|mypy[[:space:]]*:|no_type_check"
    r"|fmt[[:space:]]*:|yapf|isort|pragma|biome-ignore|@ts-|eslint-disable|shellcheck|gitleaks:[a]llow|codespell:[i]gnore"
    r"|deptry|ruff[[:space:]]*:|hadolint|check=skip|dclint|yamlfmt|prettier-ignore|gdlint|SuppressMessage"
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
_HADOLINT = re.compile(r"hadolint\s+(?:global\s+)?ignore\s*=\s*(?P<codes>[\w,\s]+)")
_BUILDKIT = re.compile(r"check\s*=\s*(?:[^#]*;)?\s*skip\s*=\s*(?P<codes>[\w,]+)")
_DCLINT = re.compile(r"dclint\s+(?P<form>disable(?:-next-line|-line|-file)?)(?![\w-])(?P<codes>(?:[ \t]+[\w-]+,?)*)")
_YAMLFMT = re.compile(r"!yamlfmt!\s*:\s*ignore")
_PRETTIER = re.compile(r"prettier-ignore(?![\w])")
_GDLINT = re.compile(r"gdlint\s*:\s*(?P<form>ignore|disable)\s*=\s*(?P<codes>[\w-]+(?:\s*,\s*[\w-]+)*)")
_PRAGMA = re.compile(r"^\s*#\s*pragma\s+warning\s+disable\b(?P<codes>[^/]*)")
_SUPPRESS = re.compile(r'SuppressMessage(?:Attribute)?\s*\(\s*"[^"]*"\s*,\s*"(?P<code>\w+)')
_GITLEAKS = re.compile(r"gitleaks:[a]llow")
_CODESPELL = re.compile(r"[^\w\s]\s?codespell" r":ignore(?![\w-])(?:[ \t]+(?P<codes>\w[\w'-]*(?:\s*,\s*\w[\w'-]*)*))?")


def _per_code(name: str, codes: str | None) -> list[str]:
    found = [c for c in re.split(r"[,\s]+", codes or "") if c]
    return [f"{name}:{code}" for code in found] or [name]


def _python_rules(segment: str) -> Iterator[str]:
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


def _hash_rules(segment: str) -> Iterator[str]:
    if found := _SHELLCHECK.match(segment):
        yield from _per_code("shellcheck", found["codes"])
    elif found := _HADOLINT.match(segment):
        yield from _per_code("hadolint-ignore", found["codes"])
    elif found := _BUILDKIT.match(segment):
        yield from _per_code("buildkit-skip", found["codes"])
    elif found := _DCLINT.match(segment):
        yield from _per_code(f"dclint-{found['form']}", found["codes"])
    elif _YAMLFMT.match(segment):
        yield "yamlfmt-ignore"
    elif _PRETTIER.match(segment):
        yield "prettier-ignore"
    elif found := _GDLINT.match(segment):
        yield from _per_code(f"gdlint-{found['form']}", found["codes"])
    elif found := _FORMAT.match(segment):
        yield f"{found['tool']}-{found['form']}"


def _c_like(text: str) -> Iterator[str]:
    segment = text.lstrip(" \t*/!{")
    if found := _BIOME.match(segment):
        yield from _per_code(found["form"], found["codes"])
    elif found := _TS.match(segment):
        yield f"ts-{found['form']}"
    elif found := _ESLINT.match(segment):
        yield from _per_code("eslint-disable", found["codes"])
    elif _PRETTIER.match(segment):
        yield "prettier-ignore"


def _code_rules(line: str) -> Iterator[str]:
    if line == NO_TYPE_CHECK:
        yield "no-type-check"
    elif found := _PRAGMA.match(line):
        yield from _per_code("pragma-warning-disable", found["codes"])
    else:
        found_codes = [f"suppress-message:{m['code']}" for m in _SUPPRESS.finditer(line)]
        yield from found_codes or ["suppress-message"]


def _raw_rules(line: str) -> Iterator[str]:
    yield from ("gitleaks-allow" for _ in _GITLEAKS.finditer(line))
    for found in _CODESPELL.finditer(line):
        yield from _per_code("codespell-ignore", found["codes"])


def _of(comment: Comment) -> Iterator[str]:
    if comment.family == CODE:
        yield from _code_rules(comment.text)
    elif comment.family == RAW:
        yield from _raw_rules(comment.text)
    elif comment.family == PYTHON:
        for segment in (s.strip() for s in comment.text.split("#")):
            for rule in _python_rules(segment):
                yield f"file-{rule}" if comment.leading and rule.startswith("type-ignore") else rule
    elif comment.family == HASH:
        for segment in comment.text.split("#"):
            yield from _hash_rules(segment.strip())
    else:
        yield from _c_like(comment.text)


def rules(comments: Iterable[Comment]) -> list[str]:
    return [rule for comment in comments for rule in _of(comment)]
