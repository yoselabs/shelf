"""A counting lease across processes: up to ``limit`` holders of a named resource.

Each unit is one :mod:`process_lock` flock (``<root>/<name>-<slot>.lock``), so the kernel frees a unit when its holder dies,
``kill -9`` included. :meth:`Leases.try_claim` is the one-unit form for a free-form key, and :class:`Pacer` spaces passes
on a key across processes and holds a shared "blocked until" for it. Waiting is a poll (``aacquire`` sleeps on the loop);
``cancel`` and ``timeout`` end it with nothing held.

:mod:`any_lease.renew` is the other kind: keep a TTL claim held elsewhere alive on a beat (:class:`KeepAlive`, :class:`AsyncKeepAlive`).
"""

from any_lease.leases import AnyLeaseError, Held, HeldAll, LeaseCancelledError, Leases, LeaseTimeoutError, Occupant, OwnLimit, Waiting
from any_lease.pace import Pacer, PaceStatus
from any_lease.renew import AsyncHeartbeat, AsyncKeepAlive, Beat, Heartbeat, KeepAlive, StopEvent, Word, akeeping, keeping

__all__ = [
    "AnyLeaseError",
    "AsyncHeartbeat",
    "AsyncKeepAlive",
    "Beat",
    "Heartbeat",
    "Held",
    "HeldAll",
    "KeepAlive",
    "LeaseCancelledError",
    "LeaseTimeoutError",
    "Leases",
    "Occupant",
    "OwnLimit",
    "PaceStatus",
    "Pacer",
    "StopEvent",
    "Waiting",
    "Word",
    "akeeping",
    "keeping",
]
