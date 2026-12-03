"""any-objectstore: an immutable-object store on a local directory or an S3-compatible bucket.

One type, ``ObjectStore``, with two backends (``LocalStore``, ``S3Store``) that answer every call the same way.
An object is written once: ``put`` is put-if-absent, and the bytes' sha256 is recorded beside them so ``stat``,
``read``, ``download`` and ``verify`` can say whether what comes back is what went in. There is no delete and no
overwrite: a different body under an existing key is an error, never a silent replacement.
"""

from __future__ import annotations

from any_objectstore._base import (
    HashMismatchError,
    KeyExistsDifferentError,
    ObjectInfo,
    ObjectMissingError,
    ObjectStore,
    ObjectStoreError,
    Source,
    Stored,
)
from any_objectstore._local import LocalStore
from any_objectstore._s3 import S3Store

__all__ = [
    "HashMismatchError",
    "KeyExistsDifferentError",
    "LocalStore",
    "ObjectInfo",
    "ObjectMissingError",
    "ObjectStore",
    "ObjectStoreError",
    "S3Store",
    "Source",
    "Stored",
]
