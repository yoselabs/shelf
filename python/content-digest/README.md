# content-digest

**Stop caring how to hash a value so the same data always gets the same id.** Standard library only.

```python
from content_digest import digest, digest_bytes, digest_file, digest_text

digest({"b": 1, "a": [1, 2]})   # same as the keys the other way round; 12 hex characters
digest(value, length=64)        # the full sha256
digest_text("any text")         # sha256 of the UTF-8 bytes, 12 hex characters
digest_bytes(b"raw")             # sha256 of the bytes as given
digest_file(path, length=64)    # sha256 of the file, streamed in 1 MiB chunks; equals hashlib's hexdigest()
canonical_json(value)           # the canonical JSON bytes (canonical_json_ascii: non-ASCII escaped like json.dumps' default)
digest_ascii(value, length=64)  # the full sha256 of that ASCII form
engine_digest(files)            # identity of an installed environment from (path, hash) pairs; installed_digest() reads this interpreter's
digest_stream(fileobj, length=64)  # the same over a binary stream, from where it stands to its end
```

## Rules

- `digest` hashes canonical JSON: sorted keys, compact separators (`,` `:`), UTF-8, non-ASCII kept.
- It refuses what JSON cannot say: a datetime, set, bytes or any other object raises `TypeError`; NaN and infinity
  raise `ValueError`; a non-string key raises `TypeError` (JSON would turn `1` into `"1"` and collide with it).
  There is no `default=str`, so a datetime and its string never hash alike. Convert first, on purpose.
- Tuples hash as lists. List order matters; key order does not.
- `digest_text` is the plain text form, not the JSON of a string: `digest("x") != digest_text("x")`.
- `length` is 1..64 (default 12); a longer digest starts with the shorter one. Outside the range raises `ValueError`.
- The digest is a short identity for display and change detection, not a security boundary.
- `digest_ascii` differs from `digest` only for non-ASCII text, which `digest` keeps as is.
- `engine_digest` is a different encoding on purpose: sha256 over `"<path> <hash>"` lines joined by `\n`, not JSON. Likewise a hash over
  a JSON list written with `json.dumps` defaults (`", "` separators, as task-loop's evidence directory names are) is not `digest`'s: do not mix them.
