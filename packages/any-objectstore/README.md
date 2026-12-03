# any-objectstore

**Stop caring where bytes live.** Put an immutable object once, by its hash, and read it back verified: on a local directory or on any
S3-compatible bucket (Backblaze B2, MinIO, S3). One type, two backends, the same answers.

**Default view:** `put` once (the same object again uploads nothing), then `read`, `download` or `verify`, each checked against the sha256 recorded with it.

**Opt-ins:** `S3Store.connect` (the `s3` extra brings boto3); a client of your own passed to `S3Store(client, bucket)`; `sha256=` on `put` to refuse bytes that do not match.

```python
from pathlib import Path
from any_objectstore import LocalStore, S3Store

store = LocalStore(Path("~/archive").expanduser())
store = S3Store.connect(                      # needs the s3 extra: any-objectstore[s3]
    endpoint_url="https://s3.us-west-004.backblazeb2.com", bucket="agent-sessions",
    access_key_id=key_id, secret_access_key=secret, prefix="v1",
)

r = store.put("sessions/ab/abcd.tar.zst", Path("abcd.tar.zst"), sha256=expected)   # Stored(key, size, sha256, created)
r.created                                # False when this very object was already there: nothing was uploaded
store.stat(key)                          # ObjectInfo(key, size, sha256) or None
store.read(key)                          # bytes, checked against the recorded sha256
store.download(key, Path("out.bin"))     # streamed, written atomically, checked
store.verify(key)                        # True / False: do the stored bytes still hash to the recorded sha256?
for o in store.list("sessions/ab/"):     # ObjectInfo(key, size) in key order; sha256 is None here
    ...
```

## Contract

| rule | behaviour |
|---|---|
| `put(key, source, *, sha256=None)` | `source` is bytes, a `Path` or a seekable binary stream. Put-if-absent: the same object already there returns `created=False` and uploads nothing. |
| a different body under a key | `KeyExistsDifferentError`; an object is never replaced. |
| `sha256` given and the bytes differ | `HashMismatchError` before anything is written. |
| the recorded hash | the sha256 is stored with the object (a `<key>.sha256` sidecar locally, object metadata on S3), so `read`, `download` and `verify` can check what comes back. |
| absent key | `stat` returns None, `exists` False; `read`, `download` and `verify` raise `ObjectMissingError`. |
| keys | relative, `/`-separated, no empty, `.` or `..` segment, no backslash, not ending in `.sha256` (a local store keeps the hash there, so every backend refuses it). `ValueError` otherwise. |
| `list(prefix)` | key order, paged on S3; it does not read metadata, so `sha256` is None. |

Deliberately absent: delete, overwrite, rename, ACLs, presigned URLs, multi-bucket, encryption (use the service's). An archive that can
delete is not an archive.

## Notes

- `S3Store(client, bucket, prefix=)` takes any client with `head_object`, `upload_fileobj`, `get_object` and `list_objects_v2`; `connect`
  builds a boto3 one. boto3 is an optional extra, imported only by `connect`.
- Large files upload through boto3's managed (multipart) transfer. Two processes putting the same key at once race benignly when the key
  is derived from the content hash: both write the same bytes. With arbitrary keys the last writer wins before the next `put` can refuse it.
- The test suite runs one contract over a directory, an in-memory fake client and a real boto3 client against a moto HTTP server.
