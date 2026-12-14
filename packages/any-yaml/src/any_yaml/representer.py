"""Choose escaped block scalars from their logical value, before fold markers."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from ruamel.yaml.representer import RoundTripRepresenter
from ruamel.yaml.scalarstring import FoldedScalarString, LiteralScalarString

from any_yaml.emitter import has_surrogate, needs_escape

if TYPE_CHECKING:
    from ruamel.yaml.nodes import Node, ScalarNode


class LosslessRepresenter(RoundTripRepresenter):
    def needs_quotes(self, text: str) -> bool:
        return needs_escape(text)

    @override
    def represent_data(self, data: object) -> Node:
        if not isinstance(data, (FoldedScalarString, LiteralScalarString)) or not self.needs_quotes(data):
            return super().represent_data(data)
        representers = self.yaml_representers
        try:
            # Keep ruamel's identity/anchor bookkeeping; change only this scalar's handler.
            self.yaml_representers = {**representers, type(data): LosslessRepresenter._escaped_block}
            return super().represent_data(data)
        finally:
            self.yaml_representers = representers

    def _escaped_block(self, data: FoldedScalarString | LiteralScalarString) -> ScalarNode:
        node = self.represent_scalar("tag:yaml.org,2002:str", str(data), style='"', anchor=data.yaml_anchor(any=True))
        header = getattr(data, "comment", None)
        if header:
            node.comment = [None, [header]]
        return node


class FlowRepresenter(LosslessRepresenter):
    @override
    def needs_quotes(self, text: str) -> bool:
        return super().needs_quotes(text) or ("\n" in text and not has_surrogate(text))
