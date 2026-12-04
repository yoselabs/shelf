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


class CeilingError(AssertionError):
    """The config is not within its reviewed exception ceiling, or is not strict about stale exceptions."""


def _parsed(config_text: str) -> ConfigParser:
    config = ConfigParser(interpolation=None)
    config.read_string(config_text)
    return config


def _edge(line: str) -> Edge:
    importer, separator, imported = line.strip().partition(" -> ")
    if not separator:
        message = f"Expected an exact import edge: {line}"
        raise CeilingError(message)
    if not all(part.isidentifier() for module in (importer, imported) for part in module.split(".")):
        message = f"An exception names one exact module, no wildcard: {line}"
        raise CeilingError(message)
    return importer, imported


def exception_lists(config_text: str) -> dict[str, set[Edge]]:
    """Contract section -> its `ignore_imports` edges; a contract with no such option is left out.

    Raises `CeilingError` for an exception set in `[DEFAULT]` (it must belong to a contract), a line that is not
    `importer -> imported`, and a wildcard or other non-module name.
    """
    config = _parsed(config_text)
    if "ignore_imports" in config.defaults():
        message = "Exceptions must belong to a contract"
        raise CeilingError(message)
    return {
        section: {_edge(line) for line in config[section]["ignore_imports"].splitlines() if line.strip()}
        for section in config.sections()
        if config.has_option(section, "ignore_imports")
    }


def check_ceiling(config_text: str, approved: Mapping[str, set[Edge]]) -> None:
    """Fail on a contract with exceptions that `approved` does not list, an edge beyond its contract's approved set, or a
    resolved exception still in `approved`.
    """
    actual = exception_lists(config_text)
    problems = [
        f"An exception-bearing contract needs a reviewed initial census: {section}" for section in sorted(actual.keys() - approved.keys())
    ]
    problems += [
        f"Exceptions grew in {section}: {sorted(edges - approved[section])}"
        for section, edges in actual.items()
        if section in approved and not edges <= approved[section]
    ]
    if not problems and actual != dict(approved):
        problems.append("Remove resolved exceptions from the approved ceiling in the same change")
    if problems:
        raise CeilingError("\n".join(problems))


def check_strict(config_text: str) -> None:
    """Fail on an exception-bearing contract that does not set its unmatched-ignore handling to `error` itself.

    A `protected` contract's key is `unmatched_ignore_imports_alerting`, any other type's `unmatched_ignore_alerting`; a
    value set in `[DEFAULT]` is refused too, so a stale exception always fails the run.
    """
    config = _parsed(config_text)
    if {_UNMATCHED, _UNMATCHED_PROTECTED}.intersection(config.defaults()):
        message = "Set unmatched-ignore handling explicitly per contract"
        raise CeilingError(message)
    problems = []
    for section in exception_lists(config_text):
        key = _UNMATCHED_PROTECTED if config[section]["type"] == _PROTECTED else _UNMATCHED
        if config[section].get(key) != "error":
            problems.append(f"{section} must set {key} = error")
    if problems:
        raise CeilingError("\n".join(problems))
