"""A fixture repo `shop` with src/ and tests/, built in a temp dir."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

SRC = {
    "src/shop/__init__.py": "",
    "src/shop/orders.py": (
        "def place(order):\n    if order and order.items:\n        return 1\n    return 0\n\n\n"
        "class Store:\n    def save(self, o):\n        return o\n\n    def get(self, k):\n        return k\n"
    ),
    "src/shop/reports.py": "def make_summary(x):\n    return x\n",
}

TESTS = {
    # `make_summary` here is the test's own helper, NOT shop.reports.make_summary: a call-name heuristic
    # picks shop.reports.make_summary (the last call before the assert); the imports say place.
    "tests/test_orders.py": (
        "from shop.orders import place, Store\n\n\n"
        "def make_summary(o):\n    return o\n\n\n"
        "def test_place_counts():\n    o = object()\n    r = place(o)\n    s = make_summary(r)\n    assert s == 0\n\n\n"
        "def test_save_then_read_back():\n    st = Store()\n    Store.save(st, 1)\n    Store.get(st, 1)\n    assert True\n\n\n"
        "def test_place_twice():\n    place(1)\n    assert place(2) == 0\n"
    ),
    "tests/test_reports.py": ("from shop import reports\n\n\ndef test_summary():\n    assert reports.make_summary(1) == 1\n"),
}


def write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    write(tmp_path, SRC | TESTS)
    return tmp_path
