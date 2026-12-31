from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from any_lease import Leases

from any_slot.errors import (
    DirtySlotError,
    DiskLowError,
    EnvironmentUnavailableError,
    KeptLimitError,
    NeedsPersonError,
    NoFreeSlotError,
    NotConfirmedError,
    RepoNotReadyError,
    SlotError,
    SlotReusedError,
)
from any_slot.evidence import Evidence
from any_slot.git import Git
from any_slot.model import Check, Claim, Config, ProbeResult, Save, SavedWork, SlotInfo
from any_slot.probe import ProbePlace, Prober
from any_slot.retire import Parts, Retirer, RetireRules
from any_slot.saves import Saves, check_label
from any_slot.slot import Slot
from any_slot.store import Store
from any_slot.tree import NAME_PREFIX, Tree, ignore_state, slot_names
from any_slot.view import View, lease_key
from any_slot.writers import Writers

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from any_lease import Held

    from any_slot.model import Preparer

__all__ = ["Pool"]


class _ReplaceError(SlotError):
    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


def _free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


class Pool:
    def __init__(self, repo: Path, preparer: Preparer, ambient: Mapping[str, str], config: Config | None = None) -> None:
        config = config or Config()
        self._repo = repo
        self._preparer = preparer
        self._root = config.root or repo / ".yose" / "slots"
        self._state = config.state or repo / ".yose" / "state"
        self._broken_root = self._root / ".broken"
        self._max_slots = config.max_slots
        self._max_broken = config.max_broken
        self._max_kept = config.max_kept
        self._min_free_gb = config.min_free_gb
        self._pinned = config.pinned
        self._also_save = config.also_save
        self._breaker_limit = config.breaker_limit
        self._breaker_window_s = config.breaker_window_s
        self._lock_wait_s = config.lock_wait_s
        self._clock = config.clock
        self._disk_free = config.disk_free or _free_gb
        self._point = config.point
        self._git = Git(ambient)
        self._leases = Leases(self._state / "leases")
        self._evidence = Evidence(self._state / "evidence")
        self._writers = config.writers or Writers()
        self._store = Store(self._state)
        self._saves = Saves(self._git, repo, self._store.finished, config.clock)
        self._tree = Tree(self._git, preparer.inputs)
        parts = Parts(self._git, self._tree, self._store, self._evidence, self._writers, self._leases)
        rules = RetireRules(
            repo,
            self._root,
            config.max_broken,
            config.breaker_limit,
            config.breaker_window_s,
            config.lock_wait_s,
            config.clock,
            config.point,
        )
        self._retirer = Retirer(parts, rules)
        self._view = View(self._evidence, self._tree, self._leases, self._root)
        place = ProbePlace(repo, self._state / "probe-work", config.lock_wait_s, config.clock)
        self._prober = Prober(self._git, preparer, self._store, self._leases, place)

    def slots(self) -> tuple[SlotInfo, ...]:
        live = [self._view.live(name) for name in slot_names(self._root)]
        broken = [self._view.broken(name) for name in slot_names(self._broken_root)]
        return (*live, *broken)

    def acquire(self, owner: str, at: str, *, ticket: str = "", restore: SavedWork | str | None = None, fresh: bool = False) -> Slot:
        check_label(owner)
        if ticket:
            check_label(ticket)
        self._guard_kept(ticket)
        work = self._pick_saved(ticket, restore)
        replaced = False
        while True:
            name, held = self._claim(at, fresh=fresh)
            self._point("acquire.claimed")
            claim = Claim(name, self._path(name), owner, ticket, at, fresh)
            try:
                return self._make_ready(claim, held, work)
            except _ReplaceError as exc:
                if replaced:
                    why = f"the replacement failed too: {exc.why}"
                    raise NeedsPersonError(name, why) from exc
                replaced = True

    def resume(self, owner: str, at: str, *, ticket: str = "") -> Slot:
        check_label(owner)
        mine = [work for work in self._saves.listing() if work.run == owner]
        if mine:
            return self.acquire(owner, at, ticket=ticket or mine[-1].ticket, restore=mine[-1])
        for name in slot_names(self._root):
            if self._evidence.read(name).get("owner") != owner:
                continue
            held = self._leases.try_claim(lease_key(name), label=owner)
            if held is None:
                continue
            self._point("resume.claimed")
            path = self._path(name)
            self._writers.stop(path)
            return Slot(self, Claim(name, path, owner, ticket, at), held)
        raise SlotReusedError(owner)

    def settled(self, owner: str) -> None:
        for work in self._saves.listing():
            if work.run == owner and work.kind == "pause":
                self._saves.delete(work.ref)

    def finish_ticket(self, ticket: str) -> None:
        self._store.add_finished(check_label(ticket))

    def saved(self) -> tuple[SavedWork, ...]:
        return self._saves.listing()

    def drop_saved(self, ref: str) -> None:
        self._saves.delete(ref)

    def create(self, count: int, at: str = "HEAD") -> tuple[SlotInfo, ...]:
        made: list[SlotInfo] = []
        for _ in range(count):
            name, held = self._make(at)
            try:
                self._point("create.worktree")
                self._ready(name, self._path(name), at)
                self._point("create.prepared")
                made.append(self._view.live(name, held=True))
            finally:
                held.release()
        return tuple(made)

    def check(self, name: str, *, scrub: bool = False, at: str = "HEAD") -> SlotInfo:
        held = self._hold_free(name)
        try:
            path = self._path(name)
            if scrub:
                self._git.run(path, "checkout", "-q", "-f", "--detach", at)
                self._git.run(path, "clean", "-ffdxq")
                self._evidence.update(name, inputs="")
                self._evidence.update(name, suspect=False)
            try:
                self._ready(name, path, at)
            except _ReplaceError as exc:
                self._retirer.retire(name, exc.why)
        finally:
            held.release()
        return self._view.live(name)

    def hold(self, name: str, owner: str = "operator") -> Slot:
        held = self._hold_free(name)
        return Slot(self, Claim(name, self._path(name), owner, "", "HEAD"), held)

    def save(self, name: str, *, ticket: str = "") -> SavedWork:
        held = self._hold_free(name)
        try:
            path = self._path(name)
            work = self._saves.write(path, ticket=ticket, run=name, kind="keep", also_save=self._also_save)
            self._tree.clean(path)
            self._evidence.update(name, owner="", ticket="")
            return work
        finally:
            held.release()

    def discard(self, name: str, *, confirm: Sequence[str]) -> SlotInfo:
        held = self._hold_free(name)
        try:
            path = self._path(name)
            files = self._tree.files(path)
            if sorted(files) != sorted(confirm):
                raise NotConfirmedError(files)
            self._tree.clean(path, nested=True)
            self._evidence.update(name, owner="", ticket="")
        finally:
            held.release()
        return self._view.live(name)

    def retire(self, name: str, why: str) -> None:
        held = self._hold_free(name)
        try:
            self._retirer.retire(name, why)
        finally:
            held.release()

    def probe(self, at: str) -> ProbeResult:
        return self._prober.probe(at)

    def reconcile(self) -> None:
        self._git.run(self._repo, "worktree", "prune", check=False)

    def finish(self, slot: Slot, save: Save | None) -> SlotInfo:
        path = slot.path
        self._writers.stop(path)
        files = self._tree.files(path)
        try:
            if files:
                if save is None:
                    self._evidence.update(slot.name, owner=slot.owner, ticket=slot.ticket)
                    raise DirtySlotError(slot.name, files)
                work = self._saves.write(path, ticket=slot.ticket, run=slot.owner, kind=save.value, also_save=self._also_save)
                self._point("finish.saved")
                if save is Save.KEEP:
                    self._saves.branch(path, work, f"yose/parked/{slot.owner}")
                self._tree.clean(path)
            self._point("finish.cleaned")
            leftover = self._tree.files(path)
            if leftover:
                self._evidence.update(slot.name, owner=slot.owner, ticket=slot.ticket)
                raise DirtySlotError(slot.name, leftover)
            self._evidence.update(slot.name, owner="", ticket=slot.ticket)
        finally:
            slot.drop_lease()
        return self._view.live(slot.name)

    def keep(self, slot: Slot, why: str) -> SlotInfo:
        self._evidence.update(slot.name, owner=slot.owner, ticket=slot.ticket, why=why)
        slot.drop_lease()
        return self._view.live(slot.name)

    def note_writer(self, slot: Slot, pgid: int) -> None:
        self._writers.note(slot.path, pgid)

    def forget_writer(self, slot: Slot, pgid: int) -> None:
        self._writers.forget(slot.path, pgid)

    def _make_ready(self, claim: Claim, held: Held, work: SavedWork | None) -> Slot:
        handed = False
        try:
            try:
                self._place(claim.name, claim.path, claim.at)
                self._point("acquire.moved")
                self._ready(claim.name, claim.path, claim.at)
            except _ReplaceError as exc:
                self._retirer.retire(claim.name, exc.why)
                raise
            self._point("acquire.verified")
            slot = self._hand_over(claim, held, work)
            handed = True
            return slot
        finally:
            if not handed:
                held.release()

    def _hand_over(self, claim: Claim, held: Held, work: SavedWork | None) -> Slot:
        self._evidence.update(claim.name, owner=claim.owner, ticket=claim.ticket, at=claim.at)
        slot = Slot(self, claim, held)
        if work is not None:
            self._saves.restore(claim.path, work)
            self._point("resume.restored")
            slot.saved = (work,)
            slot.restored = True
        return slot

    def _claim(self, at: str, *, fresh: bool) -> tuple[str, Held]:
        reasons: list[str] = []
        with self._leases.acquire("pool", 1, timeout=self._lock_wait_s):
            names = slot_names(self._root)
            ranked = sorted(names, key=lambda name: (fresh and bool(self._evidence.read(name).get("ticket")), name))
            for name in ranked:
                held = self._leases.try_claim(lease_key(name), label=name)
                if held is None:
                    reasons.append(f"{name} is acquired")
                    continue
                evidence = self._evidence.read(name)
                if evidence.get("suspect"):
                    held.release()
                    reasons.append(f"{name} waits for a person: {evidence.get('why', 'suspect')}")
                    continue
                files = self._tree.files(self._path(name))
                if files:
                    held.release()
                    reasons.append(f"{name} is dirty: {', '.join(files[:3])}")
                    continue
                return name, held
            if len(names) < self._max_slots:
                return self._make_locked(at)
        raise NoFreeSlotError(reasons)

    def _make(self, at: str) -> tuple[str, Held]:
        with self._leases.acquire("pool", 1, timeout=self._lock_wait_s):
            if len(slot_names(self._root)) >= self._max_slots:
                raise NoFreeSlotError(["the pool is full"])
            return self._make_locked(at)

    def _make_locked(self, at: str) -> tuple[str, Held]:
        free = self._disk_free(self._repo)
        if free < self._min_free_gb:
            raise DiskLowError(free, self._min_free_gb)
        number = 1 + max(
            (int(name.removeprefix(NAME_PREFIX)) for name in (*slot_names(self._root), *slot_names(self._broken_root))), default=0
        )
        name = f"{NAME_PREFIX}{number}"
        held = self._leases.try_claim(lease_key(name), label=name)
        if held is None:
            raise NoFreeSlotError([f"{name} was taken"])
        ignore_state(self._git, self._repo)
        self._root.mkdir(parents=True, exist_ok=True)
        self._git.run(self._repo, "worktree", "add", "-q", "--detach", str(self._path(name)), at)
        return name, held

    def _place(self, name: str, path: Path, at: str) -> None:
        self._writers.stop(path)
        self._git.run(path, "checkout", "-q", "-f", "--detach", at)
        self._git.run(path, "clean", "-fdq")
        left = self._tree.files(path)
        if left:
            self._evidence.update(name, owner="")
            raise DirtySlotError(name, left)

    def _ready(self, name: str, path: Path, at: str) -> None:
        digest = self._tree.digest(path)
        if self._evidence.read(name).get("inputs") != digest:
            made = self._preparer.prepare(path)
            if not made.ok:
                self._blame(name, "prepare", made, at)
            self._evidence.update(name, inputs=digest)
        outcome = self._preparer.ready(path)
        if not outcome.ok:
            outcome = self._preparer.ready(path)
        if not outcome.ok:
            self._blame(name, "ready", outcome, at)
        if self._tree.files(path):
            why = "readiness left files behind"
            raise _ReplaceError(why)

    def _blame(self, name: str, step: str, outcome: Check, at: str) -> None:
        if outcome.kind == "environment":
            raise EnvironmentUnavailableError(step, outcome.output)
        if outcome.kind == "repo":
            raise RepoNotReadyError(step, outcome.output)
        if outcome.kind == "slot":
            self._retirer.guard()
            why = f"{step}: {outcome.output[-200:]}"
            raise _ReplaceError(why)
        if self._pinned or not self._preparer.probe:
            self._evidence.update(name, suspect=True, why=f"{step} failed: {outcome.output[-200:]}")
            why = f"{step} failed and nobody can tell whose fault it is"
            raise NeedsPersonError(name, why)
        verdict = self.probe(at)
        if not verdict.ok:
            raise RepoNotReadyError(verdict.step, verdict.output)
        self._retirer.guard()
        why = f"{step} fails here and passes in a fresh checkout: {outcome.output[-200:]}"
        raise _ReplaceError(why)

    def _guard_kept(self, ticket: str) -> None:
        tickets = sorted({work.ticket for work in self._saves.listing() if work.kind == "keep" and not work.finished and work.ticket})
        if len(tickets) >= self._max_kept and ticket not in tickets:
            raise KeptLimitError(tickets)

    def _pick_saved(self, ticket: str, restore: SavedWork | str | None) -> SavedWork | None:
        if restore is None or isinstance(restore, SavedWork):
            return restore
        mine = [work for work in self._saves.listing() if work.ticket == ticket]
        return mine[-1] if mine else None

    def _hold_free(self, name: str) -> Held:
        if name not in slot_names(self._root):
            reasons = [f"{name} does not exist"]
            raise NoFreeSlotError(reasons)
        held = self._leases.try_claim(lease_key(name), label="operator")
        if held is None:
            raise NoFreeSlotError([f"{name} is acquired"])
        return held

    def _path(self, name: str) -> Path:
        return self._root / name
