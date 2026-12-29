from __future__ import annotations

import configparser
import re
import tomllib
from typing import TYPE_CHECKING
from urllib.parse import unquote

from blueprint.exception_records import Record, comma_prefix, literal, patch_text
from blueprint.model_walk import as_list, as_tables, toml_table
from blueprint.toml_spans import Spans, headers, lex, statements
from blueprint.tools import importlinter

if TYPE_CHECKING:
    from pathlib import Path

PREFIX = f"setting:{importlinter.IGNORE_SETTING}="


def import_edge(rule: str) -> str:
    return unquote(rule.removeprefix(PREFIX))


def _import_toml(text: str, contract: str, edge: str) -> str:
    entries = as_tables(toml_table(tomllib.loads(text), *importlinter.CONTRACTS_PATH[:-1]).get(importlinter.CONTRACTS_PATH[-1]))
    matches = [i for i, entry in enumerate(entries) if entry.get("name") == contract]
    if len(matches) != 1:
        message = f"import contract {contract!r} must name exactly one contract"
        raise ValueError(message)
    index = matches[0]
    raw = entries[index].get("ignore_imports", [])
    old = as_list(raw)
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in old):
        message = "ignore_imports must be an array of import edges"
        raise ValueError(message)
    if edge in old:
        return text
    start, fragment, record = _import_contract_record(text, entries, index)
    spans = Spans(fragment)
    record_path = record.path if record.inline is None else (*record.path, index)
    if places := spans.ranges.get((*record_path, "ignore_imports")):
        left, right = places[0]
        insert = start + right - 1
        return patch_text(text, [(insert, insert, comma_prefix(fragment[left:right]) + literal(edge))])
    edits = record.stamp(fragment, {"ignore_imports": [edge]})
    return patch_text(text, [(start + left, start + right, value) for left, right, value in edits])


def _import_contract_bounds(text: str, index: int, total: int) -> tuple[int, int] | None:
    tokens = lex(text)
    found = headers(tokens)
    tables = [(i, at) for i, (at, name, array) in enumerate(found) if name == importlinter.CONTRACTS_PATH and array]
    if not tables:
        return None
    if len(tables) != total:
        message = f"import contracts must use [[{'.'.join(importlinter.CONTRACTS_PATH)}]] tables"
        raise ValueError(message)
    position, at = tables[index]
    stop = tokens[found[position + 1][0]].start if position + 1 < len(found) else len(text)
    return tokens[at].start, stop


def _import_contract_record(text: str, entries: list[dict[str, object]], index: int) -> tuple[int, str, Record]:
    bounds = _import_contract_bounds(text, index, len(entries))
    start, stop = bounds or (0, len(text))
    fragment = text[start:stop]
    inline = None if bounds else Spans(fragment).ranges[*importlinter.CONTRACTS_PATH, index][0]
    parts = tuple(tuple(part) for part in statements(lex(fragment)))
    record = Record("", "import", importlinter.CONTRACTS_PATH, index, entries[index], parts, inline=inline)
    return start, fragment, record


def _import_ini(text: str, contract: str, edge: str) -> str:
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.read_string(text)
    matches = [
        s for s in parsed.sections() if s.startswith(f"{importlinter.SECTION}:") and (parsed[s].get("name") == contract or s == contract)
    ]
    if len(matches) != 1:
        message = f"import contract {contract!r} must name exactly one contract"
        raise ValueError(message)
    section = matches[0]
    blocks = list(re.finditer(r"(?m)^\[([^\]\r\n]+)\][^\n]*(?:\n|$)", text))
    index = next(i for i, match in enumerate(blocks) if match[1] == section)
    start = blocks[index].end()
    stop = blocks[index + 1].start() if index + 1 < len(blocks) else len(text)
    body = text[start:stop]
    newline = "\r\n" if "\r\n" in text else "\n"
    if edge in parsed[section].get("ignore_imports", "").splitlines():
        return text
    setting = re.search(r"(?m)^ignore_imports\s*=[^\n]*(?:\n[ \t]+[^\n]*)*", body)
    insert = start + setting.end() if setting else stop
    addition = f"{newline}    {edge}" if setting else f"{newline}ignore_imports ={newline}    {edge}{newline}"
    after = text[:insert] + addition + text[insert:]
    parsed.read_string(after)
    return after


def prepare(repo: Path, file: str, contract: str, rule: str) -> tuple[str, str]:
    edge = import_edge(rule)
    if not contract.strip() or re.fullmatch(r"[\w.*]+\s+->\s+[\w.*]+", edge) is None:
        message = f"an import exception needs --contract NAME and a rule '{PREFIX}source -> target'"
        raise ValueError(message)
    path = repo / file
    if path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
        message = "import configuration must be a regular file inside the repo"
        raise ValueError(message)
    text = path.read_bytes().decode("utf-8")
    return text, _import_toml(text, contract, edge) if file.endswith(".toml") else _import_ini(text, contract, edge)
