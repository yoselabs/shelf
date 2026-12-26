from __future__ import annotations

import re

_RELEASE = re.compile(r"v?([0-9]+(?:\.[0-9]+){2,})(?:[-+.][0-9A-Za-z][0-9A-Za-z.+-]*)?", re.ASCII)
_TWO_PART = re.compile(r"v?[0-9]+\.[0-9]+", re.ASCII)
_WRAP = "()[]{}<>,;:\"'"


def is_release(text: str) -> bool:
    return _RELEASE.fullmatch(text) is not None


def is_two_part(text: str) -> bool:
    return _TWO_PART.fullmatch(text) is not None


def release_numbers(text: str) -> tuple[int, ...] | None:
    found = _RELEASE.fullmatch(text)
    return tuple(int(n) for n in found[1].split(".")) if found else None


def printed_release(output: str) -> str | None:
    return next((t for raw in re.split(r"[\s/]+", output) if is_release(t := raw.strip(_WRAP))), None)
