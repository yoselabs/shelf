"""SQLite-on-disk lifecycle and transaction primitives; application SQL stays yours."""

from sqlite_store.cas import SqlValue, cas_update
from sqlite_store.connection import StoreConnection, StoreUnavailable
from sqlite_store.connections import SharedConnections
from sqlite_store.filesystem import clear_filesystem_cache, filesystem_allowed
from sqlite_store.migrate import SchemaError, Step, upgrade
from sqlite_store.quarantine import quarantine
from sqlite_store.schema_gate import ddl_digest, recorded_version
from sqlite_store.store import DEFAULT_BUSY_MS, Schema, Store, open_ro, open_rw
from sqlite_store.transaction import change_counter

__all__ = [
    "DEFAULT_BUSY_MS",
    "Schema",
    "SchemaError",
    "SharedConnections",
    "SqlValue",
    "Step",
    "Store",
    "StoreConnection",
    "StoreUnavailable",
    "cas_update",
    "change_counter",
    "clear_filesystem_cache",
    "ddl_digest",
    "filesystem_allowed",
    "open_ro",
    "open_rw",
    "quarantine",
    "recorded_version",
    "upgrade",
]
