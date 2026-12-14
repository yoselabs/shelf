# any-yaml

**Stop caring how ruamel is configured to read, write and append YAML that people and Git merge.**
Composes [yaml-merge](../yaml-merge/README.md) (comment-keeping write, three-way merge) and
[atomic-io](../atomic-io/README.md) (crash-safe file replace) over ruamel.yaml.

Default view: `load(text)` returns a fresh mutable YAML value; `write(path, data)` merges into authored documents,
keeping comments and key order.

Opt-ins: `read(text)` caches frozen values; `load_plain(text)` narrows to `PlainValue`; `replace(path, data)` writes
canonical bytes for generated documents. Merge, flow rendering and append operations are available below.

```python
from any_yaml import load, read, dump, merge_text, merge3_text, flow_lines, append_item, write, append_item_file
from any_yaml import load_plain, replace

load("on: yes\n")                         # {"on": "yes"}: safe, YAML 1.2, a fresh copy to change
read(text)                                # cached per content, read-only (dicts are MappingProxyType, lists tuples)
load_plain(text)                          # fresh dict[str, PlainValue], list, str, int, float, bool or None
dump({"a": 1})                            # canonical block style, one field per line
merge_text(existing, data)                # data over the author's document; comments, blank lines, key order stay
merge3_text(base, ours, theirs)           # three-way merge by entry id; None when the result is gone
flow_lines({"a/1": {"own": "x", "covers": ["p"]}})
                                          # "a/1: {own: x, covers: [p]}\n", one sorted line per key, quoting by ruamel
append_item(text, "items", {"id": "c"})   # add to a top-level block list; text above the new item is untouched
write(path, data)                         # merge_text into the file (or dump when new), atomically
replace(path, data)                       # exactly dump(data).encode("utf-8"), even over malformed old bytes
append_item_file(path, "items", item, initial="format: 1\n")
```

## Contract

- Strings round-trip unchanged through `dump` and `load`, including every YAML line-break character; NEL, LS, PS and CR use
  double-quoted escapes without wrapping. Converted blocks keep their logical value and anchor; header comments become
  trailing comments. Other scalars and all scalars containing surrogates keep ruamel's styles and encoding behavior.
- `load` and `read` raise `YAMLError` on malformed text. `read` is for hot paths that only look; change nothing in it.
- `load_plain(text) -> PlainValue` parses text already in hand, without opening a file. It recursively copies into
  text-keyed dicts, lists, strings, integers, floats, booleans and `None`. Shared nonrecursive aliases are copied;
  cyclic aliases, non-text keys, timestamps, binary and other unsupported values raise `PlainValueError`, a `YAMLError`.
  Its `.path` and message identify the location, for example `entries[3].options.patch`, with `[index]` for lists,
  bracketed key representations for non-text or unusual keys, and `$` for the root. `load` and `read` remain permissive:
  they still accept safe YAML values such as dates, binary and non-text keys.
- `flow_lines` round-trips: `load(flow_lines(m)) == m` for any text, including `"`, `\`, `: `, a leading `#`, and
  words that look like numbers. Only the top level is sorted; nested order is kept as given. Explicit-key syntax can occupy
  multiple physical lines: targeted keys use it when their escaped rendering exceeds YAML's 1,024-character simple-key limit;
  other keys and scalar styles retain ruamel's formatting.
- `append_item` never rewrites earlier text (the result starts with the old text up to the end of the list); item
  lines take the list's existing indentation. It raises `TypeError` when the key holds a non-list, `ValueError` for a flow list
  with items (`[a, b]`); a missing key, `key:` and `key: []` start a new block list.
- `write`, `replace` and `append_item_file` replace the file atomically and keep its mode; parents are created.
  `replace` never reads the destination: fresh, authored, malformed YAML and invalid UTF-8 destinations all receive exactly
  the canonical dumped bytes. Use `write` for authored documents whose comments should survive.
- `MergeConflictError` (from yaml-merge) and `YAMLError` are re-exported.
