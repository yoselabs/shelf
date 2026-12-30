from __future__ import annotations

import re
from dataclasses import dataclass

from blueprint.compose_pins import IMAGE
from blueprint.recipes.check_dockerfile_pins import ARG, COPY_FROM, FROM, MOUNT_FROM, VAR, logical_lines, substitute


@dataclass(frozen=True)
class Pin:
    path: str
    line: int
    image: str
    start: int
    end: int
    reason: str = ""


def _token(raw: str, *, compose: bool) -> str:
    if compose:
        match = IMAGE.match(raw)
        scalar = re.match(r"""\s*(?:"([^"]*)"|'([^']*)'|([^\s#]+))\s*(?:#.*)?$""", match[1]) if match else None
        return next(value for value in scalar.groups() if value is not None) if scalar else ""
    match = FROM.match(raw) or COPY_FROM.match(raw) or MOUNT_FROM.match(raw) or re.match(r"#\s*syntax\s*=\s*(\S+)", raw, re.IGNORECASE)
    return match[1] if match else ""


def _images(text: str, *, compose: bool) -> tuple[list[tuple[int, str, str, list[str]]], dict[str, tuple[int, str]]]:
    result = []
    args: dict[str, str] = {}
    declarations: dict[str, tuple[int, str]] = {}
    aliases: set[str] = set()
    seen_from = False
    source = list(enumerate(text.splitlines(), 1)) if compose else logical_lines(text)
    if not compose:
        source += [(n, raw.strip()) for n, raw in enumerate(text.splitlines(), 1) if re.match(r"\s*#\s*syntax\s*=", raw, re.IGNORECASE)]
    for number, raw in source:
        if not compose and not seen_from and (arg := ARG.match(raw)):
            if arg[2]:
                args[arg[1]] = arg[2].strip("\"'")
                declarations[arg[1]] = (number, args[arg[1]])
            continue
        token = _token(raw, compose=compose)
        if not token:
            continue
        image, missing = substitute(token, args)
        is_from = not compose and FROM.match(raw)
        local = image.lower() in aliases or image.lower() == "scratch" or image.isdigit()
        if is_from:
            seen_from = True
            if is_from[2]:
                aliases.add(is_from[2].lower())
        if local or re.search(r"\$\{?IMAGE_TAG\b", token + " " + image):
            continue
        result.append((number, token, image, missing))
    return result, declarations


def _declaration(number: int, token: str, text: str, declarations: dict[str, tuple[int, str]]) -> tuple[int, str, str]:
    if "$" not in token:
        return number, token, ""
    variable = VAR.fullmatch(token)
    name = (variable[1] or variable[3]) if variable else ""
    if name in declarations and len([m for m in VAR.finditer(text) if (m[1] or m[3]) == name]) == 1:
        target_line, literal = declarations[name]
        return target_line, literal, ""
    return number, token, "shared or composed ARG declaration; cannot safely rewrite only this reference"


def _reference_pin(path: str, text: str, item: tuple[int, str, str, list[str]], declarations: dict[str, tuple[int, str]]) -> Pin:
    number, token, image, missing = item
    target_line, literal, reason = _declaration(number, token, text, declarations)
    if missing or "$" in image:
        reason = "unresolved image variable; cannot safely locate its declaration"
    lines = text.splitlines(keepends=True)
    start = lines[target_line - 1].find(literal)
    if start < 0 or "\\\n" in lines[target_line - 1] or "`\n" in lines[target_line - 1]:
        reason = "continued image declaration; cannot safely rewrite this reference"
    begin = sum(map(len, lines[: target_line - 1])) + max(start, 0)
    return Pin(path, number, image, begin, begin + len(literal), reason)


def references(path: str, text: str, *, compose: bool) -> list[Pin]:
    images, declarations = _images(text, compose=compose)
    return [_reference_pin(path, text, item, declarations) for item in images]
