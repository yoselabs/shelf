from __future__ import annotations

import configparser
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.model_walk import as_list, as_tables, toml_table, walk

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

SECTION = "importlinter"
IGNORE_SETTING = f"{SECTION}.ignore-imports"
CONTRACTS_PATH = ("tool", SECTION, "contracts")
FILE = ".importlinter"
ACYCLIC = "acyclic_siblings"
_INI_FILES = ("setup.cfg", FILE)
_SECTION = "importlinter"
_DEFAULT_DEPTH = 10
_SHOWN = 6
_TRUE = (True, "True", "true")
_RUN = re.compile(r"(?:lint-imports|import-linter lint)\b((?:>&|[^\n;&|#])*)")
_RESTRICTIONS = {
    "forbidden": ("source_modules", "forbidden_modules"),
    "layers": ("layers",),
    "independence": ("modules",),
    "acyclic_siblings": ("ancestors",),
    "protected": ("protected_modules",),
    "private_modules": ("packages_with_private_modules",),
}


@dataclass(frozen=True)
class Config:
    file: str
    session: dict[str, object]
    contracts: list[dict[str, object]]

    @property
    def restricts(self) -> bool:
        return any(_restricts(contract) for contract in self.contracts)

    @property
    def acyclic(self) -> list[dict[str, object]]:
        return [c for c in self.contracts if c.get("type") == ACYCLIC]

    @property
    def ancestors(self) -> set[str]:
        return {a for c in self.acyclic for a in _words(c.get("ancestors"))}

    @property
    def roots(self) -> set[str]:
        key = "root_packages" if "root_packages" in self.session else "root_package"
        return set(_words(self.session.get(key)))

    def narrowings(self) -> list[str]:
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

    def layer_notices(self, folder: Path) -> tuple[str, ...]:
        contracts = [c for c in self.contracts if c.get("type") == "layers"]
        if not contracts:
            return ()
        files = walk(folder, "*.py")
        notices: list[str] = []
        for contract in contracts:
            layers = {word.strip().strip("()") for line in _words(contract.get("layers")) for word in re.split(r"[|:]", line) if word}
            containers = _words(contract.get("containers"))
            ignored = set(_words(contract.get("exhaustive_ignores")))
            missing: set[str] = set()
            for container in containers or sorted(self.roots):
                declared = {f"{container}.{name}" for name in layers} if containers else set(layers)
                declared |= {f"{container}.{name}" for name in ignored}
                missing |= _layer_children(files, folder, container) - declared
            if missing:
                names = ", ".join(sorted(missing)[:_SHOWN])
                more = f" and {len(missing) - _SHOWN} more" if len(missing) > _SHOWN else ""
                name = " ".join(str(contract.get("name", "unnamed")).split())
                notices.append(f"{self.file}: layers `{name}`: {len(missing)} unmapped direct modules: {names}{more} (information only)")
        return tuple(notices)


def _layer_children(files: list[Path], folder: Path, container: str) -> set[str]:
    children: set[str] = set()
    for base in (folder, folder / "src"):
        package = base.joinpath(*container.split("."))
        for file in files:
            if file.is_relative_to(package):
                parts = file.relative_to(package).with_suffix("").parts
                if parts[0] != "__init__" and all(part.isidentifier() for part in parts):
                    children.add(f"{container}.{parts[0]}")
    return children


def _words(value: object) -> list[str]:
    return value.split() if isinstance(value, str) else [str(v) for v in as_list(value)]


def _restricts(contract: dict[str, object]) -> bool:
    kind = str(contract.get("type", ""))
    if not contract.get("name"):
        return False
    fields = _RESTRICTIONS.get(kind)
    return fields is not None and all(_words(contract.get(field)) for field in fields)


def _shallow(depth: object) -> bool:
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
    for name in _INI_FILES:
        if (text := read(f"{folder}{name}")) is not None and (found := _ini(text)):
            return Config(f"{folder}{name}", *found)
    session = toml_table(toml(f"{folder}pyproject.toml"), "tool", _SECTION)
    return Config(f"{folder}pyproject.toml", session, as_tables(session.get("contracts"))) if session else None


def partial_runs(gate: str) -> list[str]:
    found: list[str] = []
    for arguments in _RUN.findall(re.sub(r"\{\{.*?\}\}", "", gate)):
        words = iter(arguments.split())
        for raw in words:
            word = raw.strip("\"'()\\")
            if word == "--cache-dir" or word.endswith((">", "<")):
                next(words, None)
            elif word.startswith(("--contract", "--config")):
                found.append(word.split("=", maxsplit=1)[0])
            elif word and not word.startswith("-") and ">" not in word:
                found.append(word)
    return list(dict.fromkeys(found))
