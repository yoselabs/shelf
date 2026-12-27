from __future__ import annotations

_QUOTE = "| "


def escape_unprintable(text: str) -> str:
    return "".join(char if char.isprintable() or char == "\n" else ascii(char)[1:-1] for char in text)


def fence(label: str, text: str, *, notice: str = "") -> str:
    lines = [f"{_QUOTE}{line}" for line in (escape_unprintable(text) + "\n").splitlines()]
    head = [notice] if notice else []
    return "\n".join([*head, f"BEGIN {label}", *lines, f"END {label}"])


def fence_tail(label: str, text: str, *, cap_bytes: int, notice: str = "", cut_notice: str) -> str:
    whole = fence(label, text, notice=notice)
    if _size(whole) <= cap_bytes:
        return whole
    cut = f"{notice}\n{cut_notice}" if notice else cut_notice
    if _size(fence(label, "", notice=cut)) > cap_bytes:
        msg = f"cap_bytes={cap_bytes} cannot hold the fence frame and cut notice"
        raise ValueError(msg)
    tail = text[-cap_bytes:]
    low, high = 0, len(tail)
    while low < high:
        mid = (low + high) // 2
        if _size(fence(label, tail[mid:], notice=cut)) <= cap_bytes:
            high = mid
        else:
            low = mid + 1
    return fence(label, tail[low:], notice=cut)


def _size(text: str) -> int:
    return len(text.encode("utf-8"))
