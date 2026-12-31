from __future__ import annotations

import os
import time
from contextlib import ExitStack
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_lease import Held, Leases, LeaseTimeoutError, Waiting
from process_lock import pid_namespace
from stream_proc import alive

from gate_runner.queue_ticket import publish
from gate_runner.slot_queue import order

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_lease import OwnLimit


@dataclass(frozen=True)
class GateAdmission:
    limit: OwnLimit
    priority: bool
    label: str
    meta: dict[str, str] | None


def _attempt(leases: Leases, request: GateAdmission, ticket: Path) -> Held | LeaseTimeoutError | None:
    queue = ticket.parent
    claim = Leases(queue).try_claim("admit")
    if claim is None:
        return None
    with claim:
        waiting = order(queue, now=time.time(), alive=alive, namespace=pid_namespace())
        if waiting and waiting[0] != ticket:
            return None
        try:
            return leases.acquire("gate", request.limit, timeout=0, label=request.label, meta=request.meta)
        except LeaseTimeoutError as error:
            return error


def acquire(
    leases: Leases,
    request: GateAdmission,
    *,
    timeout: float,
    on_wait: Callable[[Waiting], None],
    poll: float,
) -> Held:
    queue = leases.root / "gate-queue"
    queue.mkdir(parents=True, exist_ok=True)
    ticket = queue / f"{os.getpid()}-{time.time_ns()}.json"
    began = time.monotonic()
    held: Held | None = None
    waited = False
    pending = ExitStack()
    try:
        if request.priority:
            pending.enter_context(
                publish(
                    ticket,
                    {
                        "pid": os.getpid(),
                        "ns": pid_namespace(),
                        "created": time.time(),
                        "seconds": 0,
                        "background": False,
                        "priority": True,
                    },
                )
            )
        while True:
            attempt = _attempt(leases, request, ticket)
            if isinstance(attempt, Held):
                held = attempt
                if waited:
                    held.waited += time.monotonic() - began
                return held
            waited = True
            occupants = attempt.occupants if isinstance(attempt, LeaseTimeoutError) else leases.holders("gate", request.limit)
            elapsed = time.monotonic() - began
            on_wait(Waiting("gate", request.limit.units, elapsed, occupants))
            if elapsed >= timeout:
                name = "gate"
                raise LeaseTimeoutError(name, request.limit.units, occupants)
            time.sleep(min(poll, timeout - elapsed))
    finally:
        try:
            pending.close()
        except OSError:
            if held is not None:
                held.release()
            raise
