"""`functions` measures cc, branches, statements, fan-out and IO kinds per qualified name."""

from __future__ import annotations

from test_lineage import functions

SRC = """
import json
from pathlib import Path


def f(p, xs):
    if p and xs:
        for x in xs:
            Path(p).write_text(json.dumps(x))
    return [y for y in xs if y]


class K:
    def m(self):
        return self._a.go()

    class In:
        def n(self):
            return 1
"""


def test_cc_counts_bool_ops_comprehensions_and_branches() -> None:
    f = functions(SRC)["f"]
    assert (f.cc, f.branches) == (6, 2)


def test_fanout_and_io() -> None:
    f = functions(SRC)["f"]
    assert f.fanout == 2  # Path, json
    assert f.io == ("fs",)


def test_methods_and_nested_classes_are_keyed_by_qualified_name() -> None:
    assert set(functions(SRC)) == {"f", "K.m", "K.In.n"}
    assert functions(SRC)["K.m"].fanout == 1  # self._a


def test_hash_ignores_position_but_not_body() -> None:
    a = functions("def f():\n    return 1\n")["f"]
    b = functions("\n\ndef f():\n    return 1\n")["f"]
    c = functions("def f():\n    return 2\n")["f"]
    assert a.src_hash == b.src_hash != c.src_hash


def test_none_text_is_no_functions() -> None:
    assert functions(None) == {}
