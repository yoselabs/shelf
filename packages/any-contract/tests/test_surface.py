"""A declared public surface against the live one."""

from __future__ import annotations

import types

from hypothesis import given
from hypothesis import strategies as st

from any_contract import Drift, check_surface, surface_of


def _module(source: str) -> types.ModuleType:
    module = types.ModuleType("fake")
    exec(source, module.__dict__)  # noqa: S102 - a fixture module, built in the test
    return module


SOURCE = """
from __future__ import annotations

__all__ = ["read", "Box", "LIMIT"]

LIMIT = 3

def read(key: str, *, strict: int = 1) -> str:
    return key

class Box:
    def __init__(self, size: int) -> None:
        self.size = size

    def grow(self, by: int) -> int:
        return self.size + by

    def _hidden(self) -> None: ...
"""


def test_surface_lists_functions_classes_methods_and_constants() -> None:
    assert surface_of(_module(SOURCE)) == {
        "fake.read": "(key: 'str', *, strict: 'int' = 1) -> 'str'",
        "fake.Box": "(size: 'int') -> 'None'",
        "fake.Box.grow": "(self, by: 'int') -> 'int'",
        "fake.LIMIT": "<int>",
    }


def test_the_declared_surface_fits_itself() -> None:
    module = _module(SOURCE)
    assert check_surface(surface_of(module), module) == ()


def test_a_changed_signature_an_addition_and_a_removal_are_each_named() -> None:
    declared = surface_of(_module(SOURCE))
    changed = _module(
        SOURCE.replace("key: str", "key: int").replace('"LIMIT"]', '"LIMIT", "extra"]').replace("LIMIT = 3", "LIMIT = 3\nextra = 1")
    ).__dict__
    module = types.ModuleType("fake")
    module.__dict__.update(changed)
    del module.__dict__["Box"]
    module.__dict__["__all__"] = [n for n in changed["__all__"] if n != "Box"]
    got = {d.name: d for d in check_surface(declared, module)}
    assert got["fake.read"] == Drift("fake.read", declared["fake.read"], "(key: 'int', *, strict: 'int' = 1) -> 'str'")
    assert got["fake.extra"] == Drift("fake.extra", None, "<int>")
    assert got["fake.Box"].live is None and got["fake.Box.grow"].live is None
    assert list(got) == sorted(got)


@given(st.dictionaries(st.from_regex(r"[a-z]{1,6}", fullmatch=True), st.text(max_size=8), max_size=5))
def test_any_declared_mapping_is_compared_to_an_empty_surface_name_by_name(declared: dict[str, str]) -> None:
    module = types.ModuleType("fake")
    module.__dict__["__all__"] = []
    assert tuple(d.name for d in check_surface(declared, module)) == tuple(sorted(declared))
