"""Fence untrusted text inside an agent prompt.

The text goes between ``BEGIN <label>`` and ``END <label>`` lines, every line quoted with ``| `` and every
non-printable character escaped, so the text can neither forge a marker line nor smuggle a control sequence.
"""

from __future__ import annotations

_QUOTE = "| "


def escape_unprintable(text: str) -> str:
    """Lossless printable text: every non-printable character except newline becomes its escape (``\\x1b``)."""
    return "".join(char if char.isprintable() or char == "\n" else ascii(char)[1:-1] for char in text)


def fence(label: str, text: str, *, notice: str = "") -> str:
    """``notice`` (when given), ``BEGIN label``, the quoted lines of ``text``, ``END label``; never cuts the text."""
    lines = [f"{_QUOTE}{line}" for line in (escape_unprintable(text) + "\n").splitlines()]
    head = [notice] if notice else []
    return "\n".join([*head, f"BEGIN {label}", *lines, f"END {label}"])


def fence_tail(label: str, text: str, *, cap_bytes: int, notice: str = "", cut_notice: str) -> str:
    """:func:`fence` of the last ``cap_bytes`` UTF-8 bytes of the escaped text, ``cut_notice`` leading when anything was cut.

    The cap counts the escaped text before quoting. A multi-byte character cut by the boundary is dropped whole.
    """
    data = escape_unprintable(text).encode("utf-8")
    if len(data) <= cap_bytes:
        return fence(label, text, notice=notice)
    start = len(data) - cap_bytes
    while start < len(data) and data[start] & 0xC0 == 0x80:  # a continuation byte: the cut fell inside a character
        start += 1
    kept = data[start:].decode("utf-8")
    return fence(label, kept, notice=f"{notice}\n{cut_notice}" if notice else cut_notice)
