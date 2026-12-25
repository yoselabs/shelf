"""import-linter: its config, read as `lint-imports` reads it, and the settings that narrow its `acyclic_siblings` contract.

Facts of import-linter 2.x (`adapters/user_options.py`, `application/use_cases.py`, `contracts/acyclic_siblings.py`): the first of
setup.cfg, .importlinter (ini) and pyproject.toml that declares it is the whole config; the graph holds only the root packages, so a
wildcard ancestor silently skips any other package; `contract_types` may replace a built-in type by its name.
"""

from __future__ import annotations

import configparser
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.model_walk import as_list, as_tables, toml_table

if TYPE_CHECKING:
    from collections.abc import Callable

FILE = ".importlinter"
ACYCLIC = "acyclic_siblings"
_INI_FILES = ("setup.cfg", FILE)
_SECTION = "importlinter"
_DEFAULT_DEPTH = 10
# The tool's booleans: `true` in TOML, else exactly these words.
_TRUE = (True, "True", "true")
_RUN = re.compile(r"(?:lint-imports|import-linter lint)\b((?:>&|[^\n;&|#])*)")


@dataclass(frozen=True)
class Config:
    """The one config `lint-imports` runs in a folder: its file, its top-level options and its contracts."""

    file: str
    session: dict[str, object]
    contracts: list[dict[str, object]]

    @property
    def acyclic(self) -> list[dict[str, object]]:
        return [c for c in self.contracts if c.get("type") == ACYCLIC]

    @property
    def ancestors(self) -> set[str]:
        return {a for c in self.acyclic for a in _words(c.get("ancestors"))}

    @property
    def roots(self) -> set[str]:
        key = "root_packages" if "root_packages" in self.session else "root_package"  # the tool drops the second
        return set(_words(self.session.get(key)))

    def narrowings(self) -> list[str]:
        """Every setting that makes an `acyclic_siblings` contract check less than every import under its ancestors."""
        found: list[str] = []
        if self.acyclic and self.session.get("exclude_type_checking_imports") in _TRUE:
            found.append("`exclude_type_checking_imports`")
        types = self.session.get("contract_types")
        lines = types.splitlines() if isinstance(types, str) else [str(t) for t in as_list(types)]
        if any(line.split(": ")[0].strip() == ACYCLIC for line in lines):
            found.append(f"the `contract_types` entry that replaces `{ACYCLIC}`")
        for contract in self.acyclic:
            found += [f"`{key}`" for key in ("ignore_imports", "skip_descendants") if _words(contract.get(key))]
            if _shallow(contract.get("depth")):
                found.append(f"`depth` below {_DEFAULT_DEPTH}")
        return list(dict.fromkeys(found))


def _words(value: object) -> list[str]:
    """A set option's words: the tool takes a single string for a list, and an ini value is a string over several lines."""
    return value.split() if isinstance(value, str) else [str(v) for v in as_list(value)]


def _shallow(depth: object) -> bool:
    """A declared `depth` that is not plainly the default or more."""
    text = str(depth).strip()
    return depth is not None and not (text.isdecimal() and int(text) >= _DEFAULT_DEPTH)


def _ini(text: str) -> tuple[dict[str, object], list[dict[str, object]]] | None:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    if _SECTION not in parser.sections():
        return None
    contracts = [dict[str, object](parser[s]) for s in parser.sections() if s.startswith(f"{_SECTION}:")]
    return dict(parser[_SECTION]), contracts


def read_config(read: Callable[[str], str | None], toml: Callable[[str], dict[str, object]], folder: str) -> Config | None:
    """The config `lint-imports` runs in `folder` ("" is the root), by its precedence; None when no file declares one."""
    for name in _INI_FILES:
        if (text := read(f"{folder}{name}")) is not None and (found := _ini(text)):
            return Config(f"{folder}{name}", *found)
    session = toml_table(toml(f"{folder}pyproject.toml"), "tool", _SECTION)
    return Config(f"{folder}pyproject.toml", session, as_tables(session.get("contracts"))) if session else None


def partial_runs(gate: str) -> list[str]:
    """The arguments of a `lint-imports` command in `gate` that pick which contracts run: `--contract`, or another config file
    (every bare word is one, whatever its name)."""
    found: list[str] = []
    for arguments in _RUN.findall(re.sub(r"\{\{.*?\}\}", "", gate)):
        words = iter(arguments.split())
        for raw in words:
            word = raw.strip("\"'()\\")
            if word == "--cache-dir" or word.endswith((">", "<")):  # its value, or a redirection's target, is the next word
                next(words, None)
            elif word.startswith(("--contract", "--config")):
                found.append(word.split("=", maxsplit=1)[0])
            elif word and not word.startswith("-") and ">" not in word:
                found.append(word)
    return list(dict.fromkeys(found))
