# any-yaml — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.2.1: NEL, LS, PS and CR in strings ⇒ double-quoted escapes without unsafe wrapping through dump/load, flow, merge and append, including keys; unaffected scalars keep identical bytes, authored folds, literal blocks, header comments, anchors and UTF-8 encoding failures.
- 0.2.0: new ⇒ `replace(path, data)` atomic exact `dump(data).encode("utf-8")`, parents created, mode kept, existing bytes ignored; `load_plain(text) -> PlainValue` fresh text-keyed dict/list/scalars; `PlainValueError(YAMLError).path` for non-text keys, recursive aliases, timestamps, binary and other unsupported values; existing APIs unchanged.
- 0.1.0: new  ⇒  `load(text)` safe YAML 1.2, fresh; `read(text)` cached, frozen (dict -> MappingProxyType, list -> tuple); `dump(data)` canonical block; `merge_text(existing, data)`, `merge3_text(base, ours, theirs)` over yaml-merge; `flow_lines(mapping)` one flow mapping per sorted key; `append_item(text, key, item)`; `write(path, data)` and `append_item_file(path, key, item, *, initial="")` atomic; `YAMLError`, `MergeConflictError` re-exported.
- 0.1.1: writes through `atomic_replace_text` (atomic-io 0.3.0); requires `atomic-io>=0.3,<1`; same bytes and permissions
