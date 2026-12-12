r"""lean-wire — token-lean agent-facing wire payloads.

Three mechanisms, one job (stop a model reading noise instead of data):

- ``encode_tsv(rows, *, columns=None)`` — a **truly line-oriented** TSV codec. Unlike a
  stdlib ``csv`` writer, a cell never contains a raw tab or newline, so an agent
  can split the payload on ``\\n`` without a multi-line value tearing one record
  into several (see ``_tsv`` for the escaping contract).
- ``PruneEmpty`` — a pydantic base that drops empty fields (``None`` / ``""`` /
  ``[]`` / ``{}``) on the wire while keeping informative falsy values (``0`` /
  ``False``). Plus ``prune_dict`` (the free-function form) and
  ``dump_model_for_wire`` (the one wire-dump seam), and ``is_empty`` (the
  predicate, for a serializer that regroups or exempts keys and so cannot say
  "prune the dict").
- ``fence(label, text, *, notice=)`` / ``fence_tail(...)`` — untrusted text for a prompt, quoted line by
  line between ``BEGIN``/``END`` markers with non-printables escaped; ``fence_tail`` keeps the last N bytes.

- ``lean_openapi(document)`` / ``lean_required(nodes, defs)`` / ``can_be_empty(schema, defs)`` — the schema side of
  ``is_empty``: a field the wire leaves out is not ``required`` in the JSON schema or OpenAPI a client is generated from.

Semver is the **wire-format version**: any change to the bytes ``encode_tsv``
emits is a breaking (major) change.
"""

from __future__ import annotations

from lean_wire._fence import fence, fence_tail
from lean_wire._prune import PruneEmpty, dump_model_for_wire, is_empty, prune_dict
from lean_wire._schema import can_be_empty, lean_openapi, lean_required
from lean_wire._tsv import derive_columns, encode_tsv

__all__ = [
    "PruneEmpty",
    "can_be_empty",
    "derive_columns",
    "dump_model_for_wire",
    "encode_tsv",
    "fence",
    "fence_tail",
    "is_empty",
    "lean_openapi",
    "lean_required",
    "prune_dict",
]
