from __future__ import annotations

import os
import pwd
import sys
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from any_agent_session import current
from any_lease import LeaseCancelledError, Leases, LeaseTimeoutError, OwnLimit, Waiting
from child_env import NotFound, find
from process_lock import holder_alive, pid_namespace
from stream_proc import alive

from gate_runner.errors import GateError, StoppedError
from gate_runner.gate_queue import GateAdmission
from gate_runner.gate_queue import acquire as acquire_gate
from gate_runner.queue_ticket import publish
from gate_runner.slot_queue import InvalidTicket, order, read_ticket
from gate_runner.state import branch

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Generator, Mapping, Sequence
    from contextlib import AbstractContextManager

    from any_lease import Held

__all__ = [
    "BUSY",
    "GATE_LEASE",
    "HEAVY_ENV",
    "HEAVY_LEASE",
    "LEASED_ENV",
    "REPEAT_WAIT_NOTICE",
    "STALE_AFTER",
    "WAIT_LIMIT",
    "LeaseBusyError",
    "cpu_share",
    "default_gate_slots",
    "default_root",
    "default_test_slots",
    "gate_holder",
    "heavy_slot",
    "hold",
    "lease_label",
    "queue_order",
    "serial_slot",
    "suite_slot",
    "wait_message",
]

GATE_LEASE = "gate"
LEASED_ENV = "GATE_RUNNER_LEASED"
SERIAL_ENV = "GATE_RUNNER_SERIAL"
HEAVY_LEASE = "heavy"
HEAVY_ENV = "GATE_RUNNER_HEAVY"
DEFAULT_HEAVY_SLOTS = 2
SCANNED_SLOTS = 2
UNSCANNED_SLOTS = 5
SCANNER = "mdatp"
HOLDER_ENV = "GATE_HOLDER"
BUSY = 75
WAIT_LIMIT = 900.0
STALE_AFTER = 7200.0
REPEAT_WAIT_NOTICE = 120.0


class LeaseBusyError(GateError):
    pass


@dataclass(frozen=True)
class _QueueWait:
    reason: object


def wait_message(wait: Waiting, *, what: str = "test slot", now: float | None = None) -> str:
    holder = wait.occupants[0].holder if wait.occupants else None
    if holder is None:
        return f"waiting for a {what}, held by an unnamed run"
    age = (time.time() if now is None else now) - holder.created if holder.created else None
    held = f", held for {age / 60:.0f} min" if age is not None else ""
    hint = f"; if it hangs (no output, idle CPU): kill {holder.pid}" if age is not None and age > 600 else ""
    who = ", ".join(bit for bit in (_session(holder.meta), holder.label or "") if bit) or "an unnamed run"
    return f"waiting for a {what}, held by {who} (pid {holder.pid}{held}){hint}"


def holder_of(wait: Waiting) -> dict[str, object]:
    """Who a waiting run waits for, as data a page can print: words, pid, and when the holder took the slot (epoch seconds)."""
    holder = wait.occupants[0].holder if wait.occupants else None
    if holder is None:
        return {"who": "an unnamed run"}
    who = ", ".join(bit for bit in (_session(holder.meta), holder.label or "") if bit) or "an unnamed run"
    return {"who": who, "pid": holder.pid, **({"since": holder.created} if holder.created else {})}


def gate_holder(env: Mapping[str, str], *, home: Path, user: str, host: str, cwd: Path) -> str:
    return env.get(HOLDER_ENV, "").strip() or current(env, home=home, user=user, host=host, cwd=cwd).label()


def _session(meta: Mapping[str, object]) -> str:
    value = meta.get("holder")
    return value if isinstance(value, str) else ""


def lease_label(repo: Path, names: Sequence[str], bead: str, env: Mapping[str, str]) -> tuple[str, str]:
    same = f"gate in {repo}"
    found = branch(repo, env)
    tag = ", ".join(bit for bit in (f"branch {found}" if found else "", f"bead {bead}" if bead else "") if bit)
    label = f"{same} ({tag})" if tag else same
    steps = " ".join(names)
    return (f"{label}: {steps}"[:300] if steps else label), same


def default_gate_slots(env: Mapping[str, str]) -> int:
    if env.get("GATE_SLOTS"):
        return int(env["GATE_SLOTS"])
    try:
        find(SCANNER, env)
    except NotFound:
        return UNSCANNED_SLOTS
    return SCANNED_SLOTS


def default_test_slots(env: Mapping[str, str]) -> int:
    if env.get("GATE_TEST_SLOTS"):
        return int(env["GATE_TEST_SLOTS"])
    try:
        find(SCANNER, env)
    except NotFound:
        return min(2, max(1, (os.cpu_count() or 1) // 6))
    return 1


def cpu_share(cpus: int, env: Mapping[str, str]) -> int | None:
    root = default_root(env)
    try:
        if not sorted(root.iterdir()):
            return None
    except FileNotFoundError:
        return None
    slots = default_test_slots(env)
    owner = env.get("GATE_RUNNER_TEST_PID", str(os.getpid()))
    held = Leases(root).holders("tests", OwnLimit(slots))
    if any(one.holder is None or str(one.holder.pid) != owner for one in held):
        return max(1, cpus // slots)
    return None


def queue_order(root: Path, *, now: float) -> list[Path]:
    return order(root, now=now, alive=alive, namespace=pid_namespace())


@contextmanager
def suite_slot(root: Path, *, slots: int | None, env: Mapping[str, str], label: str, say: Callable[[str], None]) -> Generator[float]:
    if _enclosing(env, "GATE_RUNNER_TEST_PID"):
        yield 0.0
        return
    with _suite_slot(root, slots=slots, env=env, label=label, say=say) as waited:
        yield waited


@contextmanager
def _suite_slot(root: Path, *, slots: int | None, env: Mapping[str, str], label: str, say: Callable[[str], None]) -> Generator[float]:
    told = -1.0

    def waiting(wait: Waiting) -> None:
        nonlocal told
        if told < 0 or wait.elapsed - told >= REPEAT_WAIT_NOTICE:
            told = wait.elapsed
            say(wait_message(wait))

    slots = default_test_slots(env) if slots is None else slots
    if slots < 1:
        message = f"test slots must be at least 1, got {slots}"
        raise ValueError(message)
    priority = env.get("GATE_TEST_PRIORITY") == "1"
    background = env.get("GATE_BACKGROUND") == "1" and not priority
    estimate = float(env.get("GATE_TEST_ESTIMATE", "60"))
    limit = OwnLimit(max(1, slots - 1) if background else slots)
    leases = Leases(root)
    queue = root / "test-queue"
    ticket = queue / f"{os.getpid()}-{time.time_ns()}.json"
    began = time.monotonic()
    pending = ExitStack()
    try:
        queue.mkdir(parents=True, exist_ok=True)
        pending.enter_context(
            publish(
                ticket,
                {
                    "pid": os.getpid(),
                    "ns": pid_namespace(),
                    "created": time.time(),
                    "seconds": estimate,
                    "background": background,
                    "priority": priority,
                },
            )
        )
    except OSError as error:
        say(f"test queue unavailable: {error}; using the test lease")
        with leases.acquire("tests", limit, label=label, on_wait=waiting) as held:
            yield held.waited
        return
    try:
        while True:
            try:
                held = _queued_test(leases, ticket, slots=slots, limit=limit, label=label)
            except OSError as error:
                say(f"test queue unavailable: {error}; using the test lease")
                held = leases.acquire("tests", limit, label=label, on_wait=waiting)
            if not isinstance(held, _QueueWait):
                break
            waiting(Waiting("tests", slots, time.monotonic() - began, leases.holders("tests", OwnLimit(slots))))
            time.sleep(0.5)
        waited = time.monotonic() - began
        if waited >= 1:
            say(f"got a test slot after {waited:.0f}s")
        with held:
            yield waited
    finally:
        try:
            pending.close()
        except OSError as error:
            say(f"test queue cleanup unavailable: {error}")


def _queued_test(leases: Leases, ticket: Path, *, slots: int, limit: OwnLimit, label: str) -> Held | _QueueWait:
    queue = ticket.parent
    claim = Leases(queue).try_claim("admit")
    if claim is None:
        return _QueueWait("another admission holds the queue")
    with claim:
        ordered = queue_order(queue, now=time.time())
        if ticket not in ordered:
            message = f"cannot read test queue ticket {ticket}"
            raise OSError(message)
        occupied = {one.slot for one in leases.holders("tests", OwnLimit(slots))}
        free = set(range(slots)) - occupied
        for path in ordered:
            row = read_ticket(path)
            if isinstance(row, InvalidTicket):
                continue
            allowed = max(1, slots - 1) if row.background else slots
            if not free.intersection(range(allowed)):
                continue
            if path != ticket:
                return _QueueWait("another waiter is first")
            try:
                held = leases.acquire("tests", limit, timeout=0, label=label)
            except LeaseTimeoutError as error:
                return _QueueWait(error)
            try:
                ticket.unlink()
            except OSError:
                held.release()
                raise
            return held
    return _QueueWait("no eligible slot")


def _full_notice(wait: Waiting, mine_label: str, stale_after: float) -> str:
    holder = wait.occupants[0].holder if wait.occupants else None
    mine = holder is not None and (holder.label == mine_label or (holder.label or "").startswith(f"{mine_label} "))
    lead = "a gate already runs in this repo: " if mine else ""
    return f"gate: {lead}{wait_message(wait, what='gate slot')}; waited for while alive, overridden when dead or past {stale_after:.0f}s"


def default_root(env: Mapping[str, str]) -> Path:
    if env.get("GATE_LEASE_ROOT"):
        return Path(env["GATE_LEASE_ROOT"])
    if env.get("XDG_CACHE_HOME"):
        return Path(env["XDG_CACHE_HOME"]) / "gate-leases"
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".cache" / "gate-leases"


def _enclosing(env: Mapping[str, str], name: str = LEASED_ENV) -> bool:
    value = env.get(name, "")
    return value.isdigit() and int(value) > 1 and alive(int(value))


@contextmanager
def serial_slot(*, env: Mapping[str, str], label: str, say: Callable[[str], None]) -> Generator[dict[str, str]]:
    if _enclosing(env, SERIAL_ENV):
        yield dict(env)
        return
    told = -1.0

    def waiting(wait: Waiting) -> None:
        nonlocal told
        if told < 0 or wait.elapsed - told >= REPEAT_WAIT_NOTICE:
            told = wait.elapsed
            say(wait_message(wait, what="serial slot"))

    with Leases(default_root(env)).acquire("serial", OwnLimit(1), label=label, on_wait=waiting) as held:
        if held.waited > 0:
            say(f"got a serial slot after {held.waited:.1f}s")
        yield {**env, SERIAL_ENV: str(os.getpid())}


def _visible(say: Callable[[str], None]) -> Callable[[str], None]:

    def both(line: str) -> None:
        say(line)
        if not sys.stderr.isatty():
            try:
                with open("/dev/tty", "w", encoding="utf-8") as tty:  # noqa: PTH123
                    tty.write(line + "\n")
            except OSError:
                pass

    return both


@contextmanager
def hold(
    root: Path,
    *,
    slots: int,
    wait_limit: float,
    label: str,
    env: Mapping[str, str],
    say: Callable[[str], None],
    poll: float = 0.5,
    stale_after: float | None = None,
    wait_total: float | None = None,
    same: str | None = None,
    holder: str = "",
    on_wait: Callable[[Waiting], None] | None = None,
) -> Generator[dict[str, str]]:
    if slots <= 0 or _enclosing(env):
        yield dict(env)
        return
    child = {**env, LEASED_ENV: str(os.getpid())}
    stale_after = float(env.get("GATE_STALE_AFTER") or STALE_AFTER) if stale_after is None else stale_after
    say = _visible(say)
    told = -1.0
    latest: list[Waiting] = []
    mine_label = label if same is None else same
    queued = time.monotonic()

    def waiting(wait: Waiting) -> None:
        nonlocal told
        latest[:] = [wait]
        if on_wait is not None:
            on_wait(wait)
        since = time.monotonic() - queued
        if told < 0 or since - told >= REPEAT_WAIT_NOTICE:
            told = since
            say(_full_notice(wait, mine_label, stale_after))

    leases = Leases(root)
    while True:
        try:
            left = None if wait_total is None else max(0.0, wait_total - (time.monotonic() - queued))
            held = acquire_gate(
                leases,
                GateAdmission(
                    OwnLimit(max(1, slots - 1) if env.get("GATE_BACKGROUND") == "1" and env.get("GATE_TEST_PRIORITY") != "1" else slots),
                    env.get("GATE_TEST_PRIORITY") == "1",
                    label,
                    {"holder": holder} if holder else None,
                ),
                timeout=wait_limit if left is None else min(wait_limit, left),
                on_wait=waiting,
                poll=poll,
            )
            break
        except LeaseTimeoutError as timeout:
            if wait_total is not None and time.monotonic() - queued >= wait_total:
                busy = wait_message(Waiting(GATE_LEASE, slots, time.monotonic() - queued, timeout.occupants), what="gate slot")
                message = f"{busy}; not waiting (--wait {wait_total:g})"
                raise LeaseBusyError(message) from None
            occupant = timeout.occupants[0].holder if timeout.occupants else None
            age = time.time() - occupant.created if occupant is not None and occupant.created else 0.0
            if occupant is None or not holder_alive(occupant) or age > stale_after:
                why = (
                    "its holder is gone"
                    if occupant is None or not holder_alive(occupant)
                    else f"its holder (pid {occupant.pid}) is stale, {age / 60:.0f} min old"
                )
                say(f"gate: no gate slot after {wait_limit:.0f}s and {why}: running anyway, the box is shared")
                yield child
                return
            continue
        except OSError as error:
            say(f"gate: the lease folder {root} is unusable ({error}): running without a slot")
            yield child
            return
    with held:
        if held.waited > 0:
            say(f"gate: got the gate slot after {held.waited:.1f}s")
        yield child


def heavy_slot(
    root: Path,
    *,
    slots: int,
    label: str,
    env: Mapping[str, str],
    say: Callable[[str], None],
    poll: float = 0.5,
    holder: str = "",
) -> Callable[[str, threading.Event], AbstractContextManager[dict[str, str]]]:

    meta = {"holder": holder} if holder else None

    @contextmanager
    def slot(step: str, stop: threading.Event) -> Generator[dict[str, str]]:
        enclosing = env.get(HEAVY_ENV, "")
        if slots <= 0 or (enclosing.isdigit() and int(enclosing) > 1 and alive(int(enclosing))):
            yield {}
            return
        told = -1.0

        def waiting(wait: Waiting) -> None:
            nonlocal told
            if told < 0 or wait.elapsed - told >= REPEAT_WAIT_NOTICE:
                told = wait.elapsed
                say(f"gate {step}: {wait_message(wait, what='heavy slot')}")

        try:
            held = Leases(root).acquire(HEAVY_LEASE, slots, label=f"{label}: {step}", meta=meta, cancel=stop, on_wait=waiting, poll=poll)
        except LeaseCancelledError:
            raise StoppedError(step) from None
        except OSError as error:
            say(f"gate {step}: the lease folder {root} is unusable ({error}): running without a heavy slot")
            yield {}
            return
        except ValueError:
            held = Leases(root).acquire(HEAVY_LEASE, None, label=f"{label}: {step}", meta=meta, cancel=stop, on_wait=waiting, poll=poll)
        with held:
            if held.waited > 0:
                say(f"gate {step}: got a heavy slot after {held.waited:.1f}s")
            yield {HEAVY_ENV: str(os.getpid())}

    return slot
