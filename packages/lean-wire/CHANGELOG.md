# lean-wire CHANGELOG

Arrow-notation, AI-facing: `old shape ⇒ new shape`. One line per contract-shape change.

- 0.5.0: additive  ⇒  new `fence(label, text, *, notice="")` and `fence_tail(label, text, *, cap_bytes, notice="", cut_notice)`; `encode_tsv` bytes unchanged
- 0.4.0: breaking (types only)  ⇒  `prune_dict()`, `dump_model_for_wire()` `dict[str, Any]` ⇒ `dict[str, object]`

## lean-wire-v0.2.0

Additive. No existing call changes behaviour — every current caller passes
`columns=` explicitly and keeps exactly the bytes it had.

- `encode_tsv(rows, *, columns: list[str])` ⇒ `encode_tsv(rows, *, columns: list[str] | None = None)`. Omitting `columns` derives them via the new `derive_columns`. Migration: a caller that hand-rolls a column derivation should drop it and omit the argument; keep `columns=` only when you are type-driven and want a declared field order the rows may not fully populate.
- New export `derive_columns(rows) -> list[str]` — the UNION of every row's keys, first-seen order. Migration: replace any `rows[0]`-based derivation with this; reading one row as the schema deletes the keys that row happened to lack, silently.
