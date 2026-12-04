"""The exception ceiling of an import-linter config: `ignore_imports` lines may be removed, never added.

A contract's `ignore_imports` is the list of import edges it tolerates. `approved` is the reviewed census, contract section ->
edges, kept in the repo's own test; `check_ceiling` fails when the config grows past it, and when it shrank without the census
shrinking with it, so a resolved exception cannot leave a spare permission behind.
"""

from __future__ import annotations

from configparser import ConfigParser
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

Edge = tuple[str, str]  # (importer, imported): exact module names, no wildcard

_UNMATCHED = "unmatched_ignore_alerting"
_UNMATCHED_PROTECTED = "unmatched_ignore_imports_alerting"
_PROTECTED = "protected"


def _parsed(config_text: str) -> ConfigParser:
    config = ConfigParser(interpolation=None)
    config.read_string(config_text)
    return config


def exception_lists(config_text: str) -> dict[str, set[Edge]]:
    """Contract section -> its `ignore_imports` edges; a contract with no such option is left out.

    Raises `AssertionError` for an exception set in `[DEFAULT]` (it must belong to a contract), a line that is not
    `importer -> imported`, and a wildcard or other non-module name.
    """
    config = _parsed(config_text)
    assert "ignore_imports" not in config.defaults(), "Exceptions must belong to a contract"
    lists: dict[str, set[Edge]] = {}
    for section in config.sections():
        if not config.has_option(section, "ignore_imports"):
            continue
        edges: set[Edge] = set()
        for line in config[section]["ignore_imports"].splitlines():
            if not line.strip():
                continue
            importer, separator, imported = line.strip().partition(" -> ")
            assert separator, f"Expected an exact import edge: {line}"
            assert all(part.isidentifier() for module in (importer, imported) for part in module.split(".")), line
            edges.add((importer, imported))
        lists[section] = edges
    return lists


def check_ceiling(config_text: str, approved: Mapping[str, set[Edge]]) -> None:
    """Fail on a contract with exceptions that `approved` does not list, an edge beyond its contract's approved set, or a
    resolved exception still in `approved`."""
    actual = exception_lists(config_text)
    assert actual.keys() <= approved.keys(), f"An exception-bearing contract needs a reviewed initial census: {sorted(actual.keys() - approved.keys())}"
    for section, edges in actual.items():
        assert edges <= approved[section], f"Exceptions grew in {section}: {sorted(edges - approved[section])}"
    assert actual == dict(approved), "Remove resolved exceptions from the approved ceiling in the same change"


def check_strict(config_text: str) -> None:
    """Fail on an exception-bearing contract that does not set its unmatched-ignore handling to `error` itself.

    A `protected` contract's key is `unmatched_ignore_imports_alerting`, any other type's `unmatched_ignore_alerting`; a
    value set in `[DEFAULT]` is refused too, so a stale exception always fails the run.
    """
    config = _parsed(config_text)
    assert not {_UNMATCHED, _UNMATCHED_PROTECTED}.intersection(config.defaults()), "Set unmatched-ignore handling explicitly per contract"
    for section in exception_lists(config_text):
        key = _UNMATCHED_PROTECTED if config[section]["type"] == _PROTECTED else _UNMATCHED
        assert config[section].get(key) == "error", f"{section} must set {key} = error"
