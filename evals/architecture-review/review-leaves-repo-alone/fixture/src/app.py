from __future__ import annotations

from store import load


def run(path: str) -> str:
    return load(path).upper()
