"""`change_report` lists the changed functions against a base: shape before and after, tests aimed."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from test_lineage import change_report, flags, functions

if TYPE_CHECKING:
    from pathlib import Path


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.email=a@b", "-c", "user.name=n", *args], check=True, capture_output=True)


def test_a_grown_function_is_flagged_and_shows_its_aimed_tests(shop: Path) -> None:
    _git(shop, "init", "-q", "-b", "main")
    _git(shop, "add", "-A")
    _git(shop, "commit", "-qm", "base")
    branches = "".join(f"    if order == {i}:\n        return {i}\n" for i in range(12))
    tail = "    return 0\n\n\nclass Store:\n    def save(self, o):\n        return o\n\n    def get(self, k):\n        return k\n"
    (shop / "src/shop/orders.py").write_text("def place(order):\n" + branches + tail, encoding="utf-8")
    rep = change_report(shop, base="HEAD")
    assert [r.key for r in rep.rows] == ["src/shop/orders.py::place"]
    row = rep.rows[0]
    assert row.old is not None
    assert (row.old.cc, row.new.cc, row.aimed) == (3, 13, 2)
    assert row.gate == ["cc 3->13 > 10"]
    assert rep.n_gate == 1


def test_an_unchanged_body_is_not_a_row(shop: Path) -> None:
    _git(shop, "init", "-q", "-b", "main")
    _git(shop, "add", "-A")
    _git(shop, "commit", "-qm", "base")
    assert change_report(shop, base="HEAD").rows == []


def test_flags_only_fire_on_growth_past_the_cap() -> None:
    big = functions("def f(a):\n" + "".join(f"    if a == {i}:\n        return {i}\n" for i in range(12)) + "    return 0\n")["f"]
    assert flags(big, big) == ([], [])
    gate, _ = flags(None, big)
    assert gate == ["cc 0->13 > 10"]


def test_io_gain_to_two_kinds_is_a_note_never_a_gate() -> None:
    old = functions("def f(p):\n    return open(p)\n")["f"]
    new = functions("import time\n\n\ndef f(p):\n    time.sleep(1)\n    return open(p)\n")["f"]
    gate, note = flags(old, new)
    assert gate == [] and note == ["io +clock -> clock,fs"]


def test_no_merge_base_without_a_base_is_an_empty_report(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "trunk")
    rep = change_report(tmp_path)
    assert (rep.base, rep.rows) == ("none", [])
