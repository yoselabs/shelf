"""Request a drain, observe running work, reconcile what a dead owner left, and reopen only after a fresh idle check."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_outbox import Entry, Observed, State
from sqlite_store import StoreUnavailable

from any_drain.model import Boundary, Conclusion, Phase, Result, Seen, Worker

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable

    from any_outbox import Outbox

    from any_drain.gate import Gate


def _ignore(_result: Result) -> None:
    return None


def _takes_dead_owners(_entry: Entry, seen: Seen) -> bool:
    return seen is Seen.GONE


def _takes_dead_owners_and_uncertain(entry: Entry, seen: Seen) -> bool:
    return seen is Seen.GONE or entry.state is State.UNCERTAIN


@dataclass(frozen=True)
class Drain:
    """The drain protocol over a gate. The application supplies what only it knows.

    `owners` lists running work that is not an outbox entry (an agent, a child process). `observe` says whether an owner
    text (an entry's `owner`, or a `Worker.owner`) is alive, gone or unknown. `world` answers, for an entry whose owner is gone,
    whether its action happened. `me` is the owner text this process adopts entries under.
    """

    gate: Gate
    outbox: Outbox
    me: str
    observe: Callable[[str], Seen]
    world: Callable[[Entry], Observed]
    owners: Callable[[], Iterable[Worker]] = tuple
    wait: Callable[[float], None] = time.sleep
    report: Callable[[Result], None] = _ignore
    interval: float = 0.2

    def inspect(self, generation: int) -> Result:
        """Every running worker and every unfinished entry; entries of dead owners (and uncertain ones) are reconciled first."""
        return self._scan(generation, self.outbox.pending(), self.owners(), _takes_dead_owners_and_uncertain)

    def settle(self, kinds: Collection[str]) -> Result:
        """Normal startup, no drain requested: reconcile only unfinished entries of `kinds` whose owner is confirmed gone."""
        entries = tuple(entry for entry in self.outbox.pending() if entry.kind in kinds)
        try:
            return self._scan(self.gate.boundary().generation, entries, (), _takes_dead_owners)
        except (StoreUnavailable, OSError) as error:
            return Result(conclusion=Conclusion.UNAVAILABLE, error=error)

    def drain(self) -> Result:
        """Close the gate and wait until nothing runs and nothing is unfinished. Safe to repeat: it joins the request in force.

        An interrupt (KeyboardInterrupt, cancellation) propagates and leaves the fence; the next call joins the same request.
        """
        generation: int | None = None
        previous: Result | None = None
        try:
            generation = self.gate.request().generation
            self.report(Result(conclusion=Conclusion.WAITING, generation=generation))
            while True:
                found = self.inspect(generation)
                if found.conclusion is Conclusion.UNAVAILABLE:
                    return found
                if found.conclusion is Conclusion.COMPLETE:
                    if self.gate.complete(generation):
                        return found
                    if self.gate.boundary().generation != generation:
                        return Result(conclusion=Conclusion.REFUSED, generation=generation)
                if found != previous:
                    self.report(found)
                    previous = found
                self.wait(self.interval)
        except (StoreUnavailable, OSError) as error:
            return Result(conclusion=Conclusion.UNAVAILABLE, generation=generation, error=error)

    def restart(self) -> Boundary | Result:
        """The one way back to OPEN: finish a draining boundary (it is not reopened by this call), or verify idle again and reopen."""
        before = self.gate.boundary()
        if before.phase is Phase.OPEN:
            return before
        if before.phase is Phase.DRAINING:
            return self.drain()
        observed = self.inspect(before.generation)
        if observed.conclusion is not Conclusion.COMPLETE:
            return observed
        return self.gate.reopen(before) or Result(conclusion=Conclusion.REFUSED, generation=before.generation)

    def _scan(
        self,
        generation: int,
        entries: Iterable[Entry],
        workers: Iterable[Worker],
        takes: Callable[[Entry, Seen], bool],
    ) -> Result:
        active: list[Worker] = []
        uncertain: list[Worker] = []
        unresolved: list[Entry] = []
        for recorded in entries:
            entry = recorded
            seen = self.observe(entry.owner)
            if takes(entry, seen):
                settled = self.outbox.reconcile(entry, self.me, self.world)
                if settled is not None and settled.state in {State.DONE, State.RELEASED}:
                    continue
                # A competing reconciler holds it, or the world could not say: unresolved either way.
                entry = entry if settled is None else settled
                seen = Seen.UNKNOWN
            unresolved.append(entry)
            worker = Worker(subject=entry.key, owner=entry.owner)
            (uncertain if seen is not Seen.ALIVE or entry.state is State.UNCERTAIN else active).append(worker)
        for worker in workers:
            seen = self.observe(worker.owner)
            if seen is Seen.ALIVE:
                active.append(worker)
            elif seen is Seen.UNKNOWN:
                uncertain.append(worker)
        conclusion = Conclusion.UNAVAILABLE if uncertain else Conclusion.WAITING if active or unresolved else Conclusion.COMPLETE
        return Result(
            conclusion=conclusion,
            generation=generation,
            active=tuple(active),
            uncertain=tuple(uncertain),
            unresolved=tuple(unresolved),
        )
