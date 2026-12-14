"""Compact flow-style values under sorted top-level keys, quoted by ruamel
(a value with `"`, `\\`, `: `, a leading `#`, or that reads as a number is quoted correctly, never by hand)."""

import io
from collections.abc import Mapping

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from any_yaml.emitter import FlowEmitter
from any_yaml.representer import LosslessRepresenter


def _flow(value: object) -> object:
    if isinstance(value, Mapping):
        mapping = CommentedMap((k, _flow(v)) for k, v in value.items())
        mapping.fa.set_flow_style()
        return mapping
    if isinstance(value, (list, tuple)):
        seq = CommentedSeq(_flow(v) for v in value)
        seq.fa.set_flow_style()
        return seq
    return value


def flow_lines(mapping: Mapping[str, object]) -> str:
    """Sorted entries with compact flow mappings and sequences (nested order kept as given).

    The result parses back to `mapping`; explicit keys retain YAML's multiline syntax. Empty input gives an empty string.
    """
    yaml = YAML(typ="rt")
    yaml.Emitter = FlowEmitter
    yaml.Representer = LosslessRepresenter
    yaml.width = 10**9
    out = io.StringIO()
    for key in sorted(mapping):
        yaml.dump(CommentedMap([(key, _flow(mapping[key]))]), out)
    return out.getvalue()
