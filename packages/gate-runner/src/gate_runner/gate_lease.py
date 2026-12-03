"""A few gates at a time on a box (`default_gate_slots`): one more `gate-runner steps` waits instead of piling its steps on the same cores.

Overlapping gates in separate worktrees drove the load to 95-160 on a 14-core Mac (every file open is also scanned by the antivirus).
The wait is named at once (who holds the slot, by its agent session where it wrote one (`gate_holder`), since when;
on a tty and, when stderr is captured as under a git hook, on /dev/tty),
repeated in full every `REPEAT_WAIT_NOTICE` seconds, with a short tick every `TICK_WAIT_NOTICE` seconds between.
A live holder is waited for as long as it lives:
every `WAIT_LIMIT` seconds the gate
re-judges it and runs anyway only when the holder is dead (its pid is gone: a child kept the flock), unnamed, or older than
`STALE_AFTER` (a hung gate must not hang every other one). The slot is a flock (`any_lease`): the kernel frees it when its holder
dies, kill -9 included. A gate run by a gate takes no second slot: `GATE_RUNNER_LEASED` holds the pid of the gate that owns the slot
and counts only while that pid lives, so a daemon a step started cannot waive the lease of a later, unrelated gate.
"""

from __future__ import annotations

import os
import pwd
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from any_agent_session import current
from any_lease import LeaseCancelledError, Leases, LeaseTimeoutError, Waiting
from child_env import NotFound, find
from stream_proc import alive

from gate_runner.errors import GateError, StoppedError
from gate_runner.state import branch

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Generator, Mapping, Sequence
    from contextlib import AbstractContextManager

__all__ = [
    "BUSY",
    "GATE_LEASE",
    "HEAVY_ENV",
    "HEAVY_LEASE",
    "LEASED_ENV",
    "REPEAT_WAIT_NOTICE",
    "STALE_AFTER",
    "TICK_WAIT_NOTICE",
    "WAIT_LIMIT",
    "LeaseBusyError",
    "default_gate_slots",
    "default_root",
    "gate_holder",
    "heavy_slot",
    "hold",
    "lease_label",
    "tick_message",
    "wait_message",
]

GATE_LEASE = "gate"
LEASED_ENV = "GATE_RUNNER_LEASED"
HEAVY_LEASE = "heavy"
HEAVY_ENV = "GATE_RUNNER_HEAVY"  # the pid of the gate whose heavy step is running: a gate that step starts takes no second heavy slot
DEFAULT_HEAVY_SLOTS = 2
SCANNED_SLOTS = 2  # gates at once where an on-access scanner taxes every file open (Defender: load 95-160 on 14 cores with more)
UNSCANNED_SLOTS = 5
SCANNER = "mdatp"  # Microsoft Defender's command line, installed with it on macOS and Linux
HOLDER_ENV = "GATE_HOLDER"  # names the holder outright (a script, a person); else the agent session that runs the gate
BUSY = 75  # the exit code of a gate that was told not to queue (`--wait`) and found the slot held (EX_TEMPFAIL)
WAIT_LIMIT = 900.0  # seconds between re-judgements of a live holder (it is waited for, not overrun)
STALE_AFTER = 7200.0  # a holder older than this is hung (the step limit is 3600): run anyway
REPEAT_WAIT_NOTICE = 300.0  # seconds between the full "waiting" notices: a hung holder shows as a growing age, not as silence
TICK_WAIT_NOTICE = 15.0  # seconds between the short "still waiting" ticks: a queued gate under a git hook must not read as hung


class LeaseBusyError(GateError):
    """The gate slot is held and `--wait` allows no more queuing; the message names the holder."""


def wait_message(wait: Waiting, *, what: str = "test slot", now: float | None = None) -> str:
    """Who holds the slot, since when, and how to free it: a holder that hangs never releases (the kernel frees only a dead one)."""
    holder = wait.occupants[0].holder if wait.occupants else None
    if holder is None:
        return f"waiting for a {what}, held by an unnamed run"
    age = (time.time() if now is None else now) - holder.created if holder.created else None
    held = f", held for {age / 60:.0f} min" if age is not None else ""
    hint = f"; if it hangs (no output, idle CPU): kill {holder.pid}" if age is not None and age > 600 else ""
    who = ", ".join(bit for bit in (_session(holder.meta), holder.label or "") if bit) or "an unnamed run"
    return f"waiting for a {what}, held by {who} (pid {holder.pid}{held}){hint}"


def tick_message(waited: float, label: str | None, session: str = "") -> str:
    """The short "still waiting" line: seconds queued and who holds the slot (its agent session, else the repo and branch)."""
    who = session or (label or "an unnamed run").split(":")[0]
    return f"gate: still waiting for the gate slot, {waited:.0f}s, held by {who}"


def gate_holder(env: Mapping[str, str], *, home: Path, user: str, host: str, cwd: Path) -> str:
    """Who this gate runs for, as waiters read it: `$GATE_HOLDER`, else the agent session (Claude, Codex), CI or a manual run."""
    return env.get(HOLDER_ENV, "").strip() or current(env, home=home, user=user, host=host, cwd=cwd).label()


def _session(meta: Mapping[str, object]) -> str:
    """The holder name a gate wrote into its record's meta; "" in a record an older gate wrote."""
    value = meta.get("holder")
    return value if isinstance(value, str) else ""


def lease_label(repo: Path, names: Sequence[str], bead: str, env: Mapping[str, str]) -> tuple[str, str]:
    """`(label, same)`: what a waiting gate reads about the holder (`gate in /repo (branch B, bead X): a b c`), and the repo part of it."""
    same = f"gate in {repo}"
    found = branch(repo, env)
    tag = ", ".join(bit for bit in (f"branch {found}" if found else "", f"bead {bead}" if bead else "") if bit)
    label = f"{same} ({tag})" if tag else same
    steps = " ".join(names)
    return (f"{label}: {steps}"[:300] if steps else label), same


def default_gate_slots(env: Mapping[str, str]) -> int:
    """`$GATE_SLOTS`, else `SCANNED_SLOTS` when an on-access scanner is on `PATH`, else `UNSCANNED_SLOTS`."""
    if env.get("GATE_SLOTS"):
        return int(env["GATE_SLOTS"])
    try:
        find(SCANNER, env)
    except NotFound:
        return UNSCANNED_SLOTS
    return SCANNED_SLOTS


def _box_slots(leases: Leases, slots: int, root: Path, say: Callable[[str], None]) -> int:
    """`slots`, or the number this box declared first in `<root>/gate.limit` (a gate that asks for another must not crash)."""
    try:
        return leases.declare(GATE_LEASE, slots)
    except ValueError:
        declared = leases.declare(GATE_LEASE)
        say(
            f"gate: this box allows {declared} gate at once ({root / GATE_LEASE}.limit), not {slots}: {declared} stands;"
            " delete that file to change it"
        )
        return declared


def _full_notice(wait: Waiting, mine_label: str, stale_after: float) -> str:
    holder = wait.occupants[0].holder if wait.occupants else None
    mine = holder is not None and (holder.label == mine_label or (holder.label or "").startswith(f"{mine_label} "))
    lead = "a gate already runs in this repo: " if mine else ""
    return f"gate: {lead}{wait_message(wait, what='gate slot')}; waited for while alive, overridden when dead or past {stale_after:.0f}s"


def default_root(env: Mapping[str, str]) -> Path:
    """`$GATE_LEASE_ROOT`, else `$XDG_CACHE_HOME/gate-leases`, else the account's own `~/.cache/gate-leases`: never `$HOME` alone,
    which an agent sandbox rewrites (two gates on one box would then share no lock)."""
    if env.get("GATE_LEASE_ROOT"):
        return Path(env["GATE_LEASE_ROOT"])
    if env.get("XDG_CACHE_HOME"):
        return Path(env["XDG_CACHE_HOME"]) / "gate-leases"
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".cache" / "gate-leases"


def _enclosing(env: Mapping[str, str]) -> bool:
    """True when `GATE_RUNNER_LEASED` names a live gate: a value left behind by a dead one (or a bare `1`) waives nothing."""
    value = env.get(LEASED_ENV, "")
    return value.isdigit() and int(value) > 1 and alive(int(value))


def _visible(say: Callable[[str], None]) -> Callable[[str], None]:
    """`say`, and when stderr is not a terminal (a git hook captures it) the controlling terminal too, best effort."""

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
) -> Generator[dict[str, str]]:
    """Hold one of `slots` gate slots for the block; yields the environment the gate's steps run in.

    No slot is taken when `slots` is 0 or `env` names a live enclosing gate. A live, fresh holder is waited for; every `wait_limit`
    seconds it is judged again, and the block runs without a slot (and says so) only once the holder is dead, unnamed or older than
    `stale_after`. A lease folder that cannot be used warns and runs. With `wait_total` (seconds; 0: do not queue) a slot still held
    after that long raises `LeaseBusyError` naming the holder, instead of queuing on. `same` is the start of this repo's labels: a
    holder whose label is it, or starts with it and a space, is this repo's own gate (default: `label`). `holder` names who runs
    this gate (`gate_holder`); waiters print it first.
    """
    if slots <= 0 or _enclosing(env):
        yield dict(env)
        return
    child = {**env, LEASED_ENV: str(os.getpid())}
    stale_after = float(env.get("GATE_STALE_AFTER") or STALE_AFTER) if stale_after is None else stale_after
    say = _visible(say)
    told = ticked = -1.0
    latest: list[Waiting] = []
    mine_label = label if same is None else same
    queued = time.monotonic()

    def waiting(wait: Waiting) -> None:
        nonlocal told, ticked
        latest[:] = [wait]
        holder = wait.occupants[0].holder if wait.occupants else None
        since = time.monotonic() - queued  # not wait.elapsed: that restarts at each re-judgement of the holder
        if told >= 0 and since - told < REPEAT_WAIT_NOTICE and since - ticked >= TICK_WAIT_NOTICE:
            ticked = since
            say(tick_message(since, holder.label if holder else None, _session(holder.meta) if holder else ""))
        if told < 0 or since - told >= REPEAT_WAIT_NOTICE:
            told = ticked = since
            say(_full_notice(wait, mine_label, stale_after))

    leases = Leases(root)
    while True:
        try:
            slots = _box_slots(leases, slots, root, say)
            left = None if wait_total is None else max(0.0, wait_total - (time.monotonic() - queued))
            held = leases.acquire(
                GATE_LEASE,
                slots,
                timeout=wait_limit if left is None else min(wait_limit, left),
                label=label,
                meta={"holder": holder} if holder else None,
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
            if occupant is None or not alive(occupant.pid) or age > stale_after:
                why = (
                    "its holder is gone"
                    if occupant is None or not alive(occupant.pid)
                    else f"its holder (pid {occupant.pid}) is stale, {age / 60:.0f} min old"
                )
                say(f"gate: no gate slot after {wait_limit:.0f}s and {why}: running anyway, the box is shared")
                yield child
                return
            continue  # a live, fresh holder: keep queuing (waiting() repeats the notice)
        except OSError as error:
            say(f"gate: the lease folder {root} is unusable ({error}): running without a slot")
            yield child
            return
    with held:
        if held.waited > 0:  # it queued, so a waiting line was said: say the wait is over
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
    """A `slot(step, stop)` context manager for a heavy step: one of `slots` units of the `heavy` lease, queued for with a named wait.

    The gate lease bounds whole gates; with several allowed at once (or none: `slots` 0 there) their heavy steps (a type checker, tsc,
    vitest, docker) would still all start together. A heavy step waits here instead; light steps never ask. Yields the environment the
    step adds (`GATE_RUNNER_HEAVY`); no slot, and `{}`, when `slots` is 0, an enclosing heavy step is alive, or the lease folder
    is unusable.
    `stop` set while queuing raises `StoppedError`.
    """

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
        except ValueError:  # the box declared another limit first: that one stands
            held = Leases(root).acquire(HEAVY_LEASE, None, label=f"{label}: {step}", meta=meta, cancel=stop, on_wait=waiting, poll=poll)
        with held:
            if held.waited > 0:
                say(f"gate {step}: got a heavy slot after {held.waited:.1f}s")
            yield {HEAVY_ENV: str(os.getpid())}

    return slot
