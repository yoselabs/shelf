# content-digest — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.4.0: + `canonical_json(value) -> bytes`, `canonical_json_ascii(value) -> bytes` and `digest_ascii(value, *, length=12)` (non-ASCII escaped as `\uXXXX` like `json.dumps`' default; `length=64` is the full lowercase sha256); + `engine_digest(files, *, length=64)`, `installed_files()`, `installed_digest()`, `UnhashedFileError` (module `content_digest.engine`); existing behaviour unchanged. The `\n`-joined `path hash` encoding of `engine_digest` is its own, not the JSON one.
- 0.3.0: + `digest_stream(stream, *, length=12) -> str` (sha256 of a binary stream from its position to its end, 1 MiB chunks, left at its end); `digest_file` now calls it; existing functions unchanged.
- 0.2.0: + `digest_bytes(data, *, length=12) -> str`; + `digest_file(path, *, length=12) -> str` (sha256 streamed in 1 MiB chunks; `length=64` equals `hashlib.sha256(bytes).hexdigest()`); existing functions unchanged.
- 0.1.0: `digest(value, *, length=12) -> str` (sha256 of canonical JSON, sorted keys, compact, UTF-8; non-JSON types, NaN/inf and non-str keys refused); `digest_text(text, *, length=12) -> str`; `length` 1..64 else `ValueError`.
