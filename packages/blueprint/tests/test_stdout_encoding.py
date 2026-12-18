"""A non-UTF-8 stdout (Windows cp1252 when redirected) must not crash the report's glyphs."""

from __future__ import annotations

import io
import sys
from typing import TYPE_CHECKING

from blueprint import __main__ as entry

if TYPE_CHECKING:
    import pytest


def test_main_writes_non_ascii_through_a_cp1252_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", errors="strict"))
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict"))
    monkeypatch.setattr(entry, "_VERBS", {"relay": lambda _args: sys.stdout.write("✅ 🔒 ok\n") and 0})
    assert entry.main(["relay"]) == 0
    sys.stdout.flush()
    assert raw.getvalue().decode("utf-8") == "✅ 🔒 ok\n"
