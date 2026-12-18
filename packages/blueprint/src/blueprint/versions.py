"""One grammar for a release version, matched against the whole string, ASCII digits only.

A prefix match let `1.2.3 || 2`, `1.2.3x` and unicode digits through as "exact", and a search truncated `4.7.2.stable` to `4.7.2`.
Every reader of a version (mise pins, owner copies, tool output, the .NET SDK) goes through here.
"""

from __future__ import annotations

import re

# `v`, three or more dotted numbers, then an optional label (`-stable`, `+build.5`, `.mono`) with no space, range or wildcard.
_RELEASE = re.compile(r"v?([0-9]+(?:\.[0-9]+){2,})(?:[-+.][0-9A-Za-z][0-9A-Za-z.+-]*)?", re.ASCII)
_TWO_PART = re.compile(r"v?[0-9]+\.[0-9]+", re.ASCII)
# What a tool's version line wraps around a token: `(1.2.3)`, `1.2.3,`.
_WRAP = "()[]{}<>,;:\"'"


def is_release(text: str) -> bool:
    """Whether `text` is, in full, a release of three or more numbers."""
    return _RELEASE.fullmatch(text) is not None


def is_two_part(text: str) -> bool:
    """Whether `text` is, in full, `x.y` (exact only for a tool numbered that way)."""
    return _TWO_PART.fullmatch(text) is not None


def release_numbers(text: str) -> tuple[int, ...] | None:
    """The numbers of a release given in full, else `None`."""
    found = _RELEASE.fullmatch(text)
    return tuple(int(n) for n in found[1].split(".")) if found else None


def printed_release(output: str) -> str | None:
    """The first token of a tool's version output that is a whole release (`bd version 1.3.1 (c1c4b642a)` -> `1.3.1`)."""
    return next((t for raw in re.split(r"[\s/]+", output) if is_release(t := raw.strip(_WRAP))), None)
