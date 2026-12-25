from __future__ import annotations

_QUOTE = "| "


def escape_unprintable(text: str) -> str:
    return "".join(char if char.isprintable() or char == "\n" else ascii(char)[1:-1] for char in text)


def fence(label: str, text: str, *, notice: str = "") -> str:
    lines = [f"{_QUOTE}{line}" for line in (escape_unprintable(text) + "\n").splitlines()]
    head = [notice] if notice else []
    return "\n".join([*head, f"BEGIN {label}", *lines, f"END {label}"])


def fence_tail(label: str, text: str, *, cap_bytes: int, notice: str = "", cut_notice: str) -> str:
    data = escape_unprintable(text).encode("utf-8")
    if len(data) <= cap_bytes:
        return fence(label, text, notice=notice)
    start = len(data) - cap_bytes
    while start < len(data) and data[start] & 0xC0 == 0x80:
        start += 1
    kept = data[start:].decode("utf-8")
    return fence(label, kept, notice=f"{notice}\n{cut_notice}" if notice else cut_notice)
