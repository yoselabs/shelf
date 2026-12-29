from __future__ import annotations

import io
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.representer import RoundTripRepresenter

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from ruamel.yaml.nodes import ScalarNode

FENCE = "---"


def _represent_str(representer: RoundTripRepresenter, data: str) -> ScalarNode:
    if "  " in data:
        return representer.represent_scalar("tag:yaml.org,2002:str", data, style='"')
    return representer.represent_str(data)


class _Representer(RoundTripRepresenter):
    pass


_Representer.add_representer(str, _represent_str)


def round_trip_yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.Representer = _Representer
    yaml.preserve_quotes = True
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


_LOADER = round_trip_yaml()


class FrontmatterError(ValueError):
    pass


@dataclass
class Document:
    frontmatter: dict[str, object]
    body: str

    def __str__(self) -> str:
        return dump(self)

    def with_frontmatter(self, frontmatter: Mapping[str, object], *, body: str | None = None) -> Document:
        from yaml_merge import merge_into  # noqa: PLC0415

        merged = cast("dict[str, object]", merge_into(self.frontmatter, frontmatter))
        return Document(frontmatter=merged, body=self.body if body is None else body)


def parse(text: str) -> Document:
    if not text.startswith(FENCE):
        return Document(frontmatter={}, body=text)
    lines = text.splitlines(keepends=True)
    closing = next((i for i in range(1, len(lines)) if lines[i].rstrip("\n\r") == FENCE), None)
    if closing is None:
        msg = "unclosed frontmatter fence"
        raise FrontmatterError(msg)
    fm_text = "".join(lines[1:closing])
    body = "".join(lines[closing + 1 :]).removeprefix("\n")
    try:
        loaded: object = _LOADER.load(fm_text) if fm_text.strip() else None
    except YAMLError as exc:
        msg = f"malformed frontmatter YAML: {exc}"
        raise FrontmatterError(msg) from exc
    parsed: object = loaded if loaded is not None else {}
    if not isinstance(parsed, dict):
        msg = "frontmatter must be a YAML mapping"
        raise FrontmatterError(msg)
    return Document(frontmatter=cast("dict[str, object]", parsed), body=body)


def read(path: Path) -> Document:
    return parse(path.read_text(encoding="utf-8"))


def dump(doc: Document) -> str:
    if not doc.frontmatter:
        return doc.body
    buf = io.StringIO()
    round_trip_yaml().dump(doc.frontmatter, buf)
    fm = buf.getvalue()
    if not fm.endswith("\n"):
        fm += "\n"
    return f"{FENCE}\n{fm}{FENCE}\n{doc.body}"


def write(path: Path, doc: Document) -> None:
    atomic_write_text(path, dump(doc))
