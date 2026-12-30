from __future__ import annotations

import configparser
import posixpath
import tomllib
from itertools import starmap
from typing import TYPE_CHECKING
from urllib.parse import unquote

from blueprint.model_walk import as_list, as_tables, toml_table
from blueprint.tools import setting_extra

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

PREFIX = "setting:"
NEW_TOOLS = frozenset({"setting:knip", "setting:dependency-cruiser", "setting:typos", "setting:hadolint"})
RUFF_PER_FILE = "ruff.per-file-ignores"
PYREFLY_ERRORS = "pyrefly.errors"
_PYPROJECT = "pyproject.toml"
_SETUP = "setup.cfg"
_GITLEAKS_IGNORE = ".gitleaksignore"
_CODESPELL_LISTS = ("skip", "ignore-words-list", "uri-ignore-words-list")
_CODESPELL_WHOLE = ("ignore-words", "exclude-file", "ignore-regex", "ignore-multiline-regex")
_COVERAGE = {"run": ("omit",), "report": ("omit", "exclude-lines", "exclude-also", "partial-branches", "partial-also")}
_IMPORTLINTER = ("ignore-imports", "exhaustive-ignores")
_DEPTRY = ("ignore", "exclude", "extend-exclude")
_GITLEAKS = ("paths", "regexes", "stopwords", "commits")
_SHELLCHECK = "disable="

Found = tuple[str, str]


def _setting_words(value: object, separator: str) -> list[str]:
    if isinstance(value, str):
        return [w.strip() for line in value.splitlines() for w in line.split(separator) if w.strip()]
    return [str(v) for v in as_list(value)]


def _dashed(table: dict[str, object]) -> dict[str, object]:
    return {key.replace("_", "-"): value for key, value in table.items()}


def _keys(tool: str, table: dict[str, object], keys: tuple[str, ...], separator: str) -> Iterator[Found]:
    held = _dashed(table)
    for key in keys:
        yield from ((f"{tool}.{key}", word) for word in _setting_words(held.get(key, []), separator))


def _codespell(table: dict[str, object]) -> Iterator[Found]:
    yield from _keys("codespell", table, _CODESPELL_LISTS, ",")
    yield from _keys("codespell", table, _CODESPELL_WHOLE, "\n")


def _coverage(sections: Callable[[str], dict[str, object]]) -> Iterator[Found]:
    for section, keys in _COVERAGE.items():
        yield from _keys("coverage", sections(section), keys, "\n")


def _contracts(contracts: list[dict[str, object]]) -> Iterator[Found]:
    for contract in contracts:
        yield from _keys("importlinter", contract, _IMPORTLINTER, "\n")


def _deptry(table: dict[str, object]) -> Iterator[Found]:
    yield from _keys("deptry", table, _DEPTRY, ",")
    for code, names in toml_table(_dashed(table).get("per-rule-ignores")).items():
        yield from ((f"deptry.per-rule-ignores.{code}", word) for word in _setting_words(names, "|"))


def _per_file(table: dict[str, object]) -> Iterator[Found]:
    for key in ("per-file-ignores", "extend-per-file-ignores"):
        for pattern, codes in toml_table(_dashed(table).get(key)).items():
            yield from ((RUFF_PER_FILE, f"{pattern}:{code}") for code in map(str, as_list(codes)))


def _ruff(table: dict[str, object]) -> Iterator[Found]:
    yield from _per_file(table)
    yield from _per_file(toml_table(table, "lint"))


def _pyrefly_switches(table: dict[str, object]) -> Iterator[Found]:
    for kind, value in toml_table(table, "errors").items():
        if value not in {"error", True}:
            yield PYREFLY_ERRORS, f"{kind}:{value}"


def _project_ignores(data: dict[str, object]) -> Iterator[Found]:
    tool = toml_table(data, "tool")
    yield from _codespell(toml_table(tool, "codespell"))
    yield from _coverage(lambda section: toml_table(tool, "coverage", section))
    yield from _contracts(as_tables(toml_table(tool, "importlinter").get("contracts")))
    yield from _deptry(toml_table(tool, "deptry"))
    yield from _ruff(toml_table(tool, "ruff"))
    yield from _pyrefly_switches(toml_table(tool, "pyrefly"))


def _ini_ignores(text: str) -> Iterator[Found]:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    for name in parser.sections():
        table: dict[str, object] = dict(parser[name])
        if name == "codespell":
            yield from _codespell(table)
        elif (section := name.removeprefix("coverage:")) in _COVERAGE:
            yield from _keys("coverage", table, _COVERAGE[section], "\n")
        elif name.startswith("importlinter:contract"):
            yield from _contracts([table])


def _allowlists(table: dict[str, object]) -> Iterator[Found]:
    for allowed in (toml_table(table.get("allowlist")), *as_tables(table.get("allowlists"))):
        for key in _GITLEAKS:
            yield from ((f"gitleaks.{key}", str(v)) for v in as_list(allowed.get(key)))


def _gitleaks(data: dict[str, object]) -> Iterator[Found]:
    yield from _allowlists(data)
    for rule in as_tables(data.get("rules")):
        yield from _allowlists(rule)
    yield from (("gitleaks.disabledRules", str(v)) for v in as_list(toml_table(data, "extend").get("disabledRules")))


def _meant_lines(text: str) -> Iterator[str]:
    for line in text.splitlines():
        if (found := line.strip()) and not found.startswith("#"):
            yield found


def _shellcheck_codes(text: str) -> Iterator[Found]:
    for line in _meant_lines(text):
        if line.startswith(_SHELLCHECK):
            codes = line.removeprefix(_SHELLCHECK).partition("#")[0]
            yield from (("shellcheck.disable", code) for code in _setting_words(codes.strip().strip("\"'"), ","))


def _fingerprints(text: str) -> Iterator[Found]:
    return (("gitleaks.fingerprint", line) for line in _meant_lines(text))


def _parsed_toml(read: Callable[[dict[str, object]], Iterator[Found]]) -> Callable[[str], Iterator[Found]]:
    return lambda text: read(tomllib.loads(text))


_READERS: dict[str, Callable[[str], Iterator[Found]]] = {
    _PYPROJECT: _parsed_toml(_project_ignores),
    "ruff.toml": _parsed_toml(_ruff),
    ".ruff.toml": _parsed_toml(_ruff),
    "pyrefly.toml": _parsed_toml(_pyrefly_switches),
    ".codespellrc": _ini_ignores,
    ".coveragerc": _ini_ignores,
    ".importlinter": _ini_ignores,
    _SETUP: _ini_ignores,
    "tox.ini": _ini_ignores,
    ".shellcheckrc": _shellcheck_codes,
    "shellcheckrc": _shellcheck_codes,
    "gitleaks.toml": _parsed_toml(_gitleaks),
    ".gitleaks.toml": _parsed_toml(_gitleaks),
    _GITLEAKS_IGNORE: _fingerprints,
}
NAMES = tuple(_READERS)


def _encoded(value: str) -> str:
    for raw, written in (("%", "%25"), (" ", "%20"), ("*", "%2A"), ("?", "%3F"), ("\n", "%0A")):
        value = value.replace(raw, written)
    return value


def rule(key: str, value: str) -> str:
    return f"{PREFIX}{key}={_encoded(value)}"


def parted(found: str) -> tuple[str, str]:
    key, _, value = found.removeprefix(PREFIX).partition("=")
    return key, value


def excluded_path(found: str) -> str | None:
    key, value = parted(found)
    if key in {
        "codespell.skip",
        "coverage.omit",
        "deptry.exclude",
        "deptry.extend-exclude",
    }:
        return unquote(value)
    return None


def rules(path: str, text: str) -> list[str | setting_extra.Skipped]:
    if setting_extra.holds(posixpath.basename(path)):
        return [
            rule(key, value) if isinstance(value, str) else setting_extra.Skipped(key, value.expression)
            for key, value in setting_extra.entries(posixpath.basename(path), text)
        ]
    reader = _READERS.get(posixpath.basename(path))
    if reader is None:
        return []
    return list(starmap(rule, reader(text)))
