from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

import any_yaml

from any_document_store import Document, FileSettings, FormatError

if TYPE_CHECKING:
    from pathlib import Path


class TinyYAML:
    name = "plain"
    suffix = ".yml"
    stamp = "1"

    def decode(self, data: bytes) -> Document:
        try:
            return Document(any_yaml.load_plain(data.decode()))
        except any_yaml.YAMLError as error:
            raise FormatError(str(error)) from error

    def encode(self, name: str, document: Document, /) -> bytes:
        if document.body is not None:
            message = "plain documents cannot have a body"
            raise ValueError(message)
        return any_yaml.dump(document.value).encode()


YAML = TinyYAML()


def settings(directory: Path) -> FileSettings:
    return FileSettings(
        format=YAML,
        journal=directory.parent / (directory.name + ".undo"),
        envelope="contract-undo",
        guard=nullcontext,
        create_only=lambda name: name.startswith("history/"),
        retain=lambda path: False,
        prefix=".owned-",
    )
