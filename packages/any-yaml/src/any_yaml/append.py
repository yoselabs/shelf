"""Append an item to a top-level block list of a YAML file as text: what is above the new item is never rewritten, so
Git sees one added block and a ledger that must stay append-only can be checked by prefix."""

import re
from pathlib import Path

from atomic_io import atomic_replace_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.nodes import MappingNode, ScalarNode

from any_yaml.emitter import SIMPLE_KEY_LIMIT, needs_escape, quoted_key
from any_yaml.read import load
from any_yaml.write import dump

_ITEM = re.compile(r"^( *)- ")


def _key_header(key: str) -> str:
    if needs_escape(key):
        rendered = quoted_key(key)
        return rendered + ":\n" if len(rendered) <= SIMPLE_KEY_LIMIT else dump({key: None})
    if "\n" in key:
        return dump({key: None})
    return f"{key}:\n"


def _key_line(text: str, key: str) -> int | None:
    document = YAML(typ="safe", pure=True).compose(text)
    if not isinstance(document, MappingNode):
        return None
    lines = text.splitlines(keepends=True)
    for key_node, value_node in document.value:
        if not isinstance(key_node, ScalarNode) or key_node.tag != "tag:yaml.org,2002:str" or key_node.value != key:
            continue
        # Marks count YAML line breaks, including CR; the colon can follow an explicit key on another line.
        for index in range(key_node.end_mark.line, value_node.start_mark.line + 1):
            start = key_node.end_mark.column if index == key_node.end_mark.line else 0
            if lines[index][start:].lstrip().startswith(":"):
                return index
    return None


def _block_end(lines: list[str], start: int) -> int:
    """Index after the last content line of the block that starts below line `start`."""
    end = start + 1
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if not line.strip():
            continue
        if line[0] not in " -#\t":
            break
        if line[0] != "#":
            end = index + 1
    return end


def append_item(text: str, key: str, item: object) -> str:
    """`text` with `item` added as the last entry of the top-level list `key` (created at the end when absent).

    Item lines take the indentation the list already uses (two spaces when it is new). Raises TypeError when the document is
    not a mapping or `key` holds a non-list, ValueError when its list is not a block list (`[a, b]`)."""
    document = load(text) if text.strip() else dict[str, object]()
    if not isinstance(document, dict):
        message = "append_item: the document is not a mapping"
        raise TypeError(message)
    current = document.get(key)
    if current is not None and not isinstance(current, list):
        message = f"append_item: {key!r} is not a list"
        raise TypeError(message)
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    header = _key_header(key)
    at = _key_line("".join(lines), key)
    if at is None:
        lines.extend(header.splitlines(keepends=True))
        at = len(lines) - 1
    elif current is not None and not current:
        lines[at] = (
            lines[at][: lines[at].index(":") + 1] + "\n" if lines[at].lstrip().startswith(":") else header.splitlines(keepends=True)[-1]
        )
    end = _block_end(lines, at)
    found = next((m for m in map(_ITEM.match, lines[at + 1 : end]) if m), None)
    indent = found.group(1) if found else "  "
    block = [f"{indent}{line}\n" if line else "\n" for line in dump([item]).splitlines()]
    result = "".join(lines[:end] + block + lines[end:])
    try:
        extended = load(result) == {**document, key: [*(current or []), item]}
    except YAMLError:
        extended = False
    if not extended:
        message = f"append_item: {key!r} is not a block list this can extend"
        raise ValueError(message)
    return result


def append_item_file(path: Path, key: str, item: object, *, initial: str = "") -> None:
    """`append_item` on the file at `path` (atomically); a missing file starts from `initial`, e.g. `format: 1\\n`."""
    text = path.read_text(encoding="utf-8") if path.exists() else initial
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_replace_text(path, append_item(text, key, item))
