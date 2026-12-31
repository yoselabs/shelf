from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, cast

import content_digest
from any_lease import Leases

from any_slot.errors import (
    BrokenLimitError,
    DirtySlotError,
    DiskLowError,
    EnvironmentUnavailableError,
    KeptLimitError,
    NeedsPersonError,
    NoFreeSlotError,
    NotConfirmedError,
    PoolUnstableError,
    RepoNotReadyError,
    SlotError,
    SlotReusedError,
)
from any_slot.evidence import Evidence
from any_slot.git import Git
from any_slot.model import Check, Claim, Config, ProbeResult, Save, SavedWork, SlotInfo
from any_slot.saves import Saves, check_label
from any_slot.slot import Slot
from any_slot.writers import Writers

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import Final

    from any_lease import Held

    from any_slot.model import Preparer

__all__ = ["Pool"]

_PROBE_TTL_S: Final = 600.0
_NAME_PREFIX: Final = "slot-"
_MIN_ENTRY: Final = 4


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
        self._saves = Saves(self._git, repo, self._finished_tickets, config.clock)

    def slots(self) -> tuple[SlotInfo, ...]:
        live = [self._info(name) for name in self._names(self._root)]
        broken = [self._broken_info(name) for name in self._names(self._broken_root)]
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
            path = self._path(name)
            try:
                self._place(name, path, at)
                self._point("acquire.moved")
                self._ready(name, path, at)
            except _ReplaceError as exc:
                self._retire_held(name, exc.why)
                held.release()
                if replaced:
                    raise NeedsPersonError(name, f"the replacement failed too: {exc.why}") from exc
                replaced = True
                continue
            except BaseException:
                held.release()
                raise
            self._point("acquire.verified")
            return self._hand_over(Claim(name, path, owner, ticket, at, fresh), held, work)

    def resume(self, owner: str, at: str, *, ticket: str = "") -> Slot:
        check_label(owner)
        mine = [work for work in self._saves.listing() if work.run == owner]
        if mine:
            return self.acquire(owner, at, ticket=ticket or mine[-1].ticket, restore=mine[-1])
        for name in self._names(self._root):
            if self._evidence.read(name).get("owner") != owner:
                continue
            held = self._leases.try_claim(self._lease(name), label=owner)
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
        done = self._finished_tickets() | {check_label(ticket)}
        self._write_json(self._state / "finished.json", sorted(done))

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
                made.append(self._info(name, held=True))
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
                self._retire_held(name, exc.why)
        finally:
            held.release()
        return self._info(name)

    def hold(self, name: str, owner: str = "operator") -> Slot:
        held = self._hold_free(name)
        return Slot(self, Claim(name, self._path(name), owner, "", "HEAD"), held)

    def save(self, name: str, *, ticket: str = "") -> SavedWork:
        held = self._hold_free(name)
        try:
            path = self._path(name)
            work = self._saves.write(path, ticket=ticket, run=name, kind="keep", also_save=self._also_save)
            self._clean(path)
            self._evidence.update(name, owner="", ticket="")
            return work
        finally:
            held.release()

    def discard(self, name: str, *, confirm: Sequence[str]) -> SlotInfo:
        held = self._hold_free(name)
        try:
            path = self._path(name)
            files = self._files(path)
            if sorted(files) != sorted(confirm):
                raise NotConfirmedError(files)
            self._clean(path, nested=True)
            self._evidence.update(name, owner="", ticket="")
        finally:
            held.release()
        return self._info(name)

    def retire(self, name: str, why: str) -> None:
        held = self._hold_free(name)
        try:
            self._retire_held(name, why)
        finally:
            held.release()

    def probe(self, at: str) -> ProbeResult:
        commit = self._git.out(self._repo, "rev-parse", f"{at}^{{commit}}").strip()
        cached = self._read_map(self._state / "probe" / f"{commit}.json")
        if cached and self._clock() - float(str(cached.get("at", 0))) < _PROBE_TTL_S:
            return ProbeResult(cached.get("ok") is True, str(cached.get("step", "")), str(cached.get("output", "")), 0.0, 0.0)
        with self._leases.acquire("probe", 1, timeout=self._lock_wait_s):
            scratch = self._state / "probe-work" / commit[:12]
            shutil.rmtree(scratch, ignore_errors=True)
            scratch.parent.mkdir(parents=True, exist_ok=True)
            self._git.run(self._repo, "worktree", "add", "-q", "--detach", str(scratch), commit)
            try:
                began = self._clock()
                made = self._preparer.prepare(scratch)
                middle = self._clock()
                step, outcome = ("prepare", made)
                if made.ok:
                    step, outcome = ("ready", self._preparer.ready(scratch))
                result = ProbeResult(outcome.ok, step, outcome.output, middle - began, self._clock() - middle)
            finally:
                self._git.run(self._repo, "worktree", "remove", "--force", str(scratch), check=False)
                shutil.rmtree(scratch, ignore_errors=True)
        self._write_json(
            self._state / "probe" / f"{commit}.json",
            {"at": self._clock(), "ok": result.ok, "step": result.step, "output": result.output},
        )
        return result

    def reconcile(self) -> None:
        self._git.run(self._repo, "worktree", "prune", check=False)

    def finish(self, slot: Slot, save: Save | None) -> SlotInfo:
        path = slot.path
        self._writers.stop(path)
        files = self._files(path)
        try:
            if files:
                if save is None:
                    self._evidence.update(slot.name, owner=slot.owner, ticket=slot.ticket)
                    raise DirtySlotError(slot.name, files)
                work = self._saves.write(path, ticket=slot.ticket, run=slot.owner, kind=save.value, also_save=self._also_save)
                self._point("finish.saved")
                if save is Save.KEEP:
                    self._saves.branch(path, work, f"yose/parked/{slot.owner}")
                self._clean(path)
            self._point("finish.cleaned")
            leftover = self._files(path)
            if leftover:
                self._evidence.update(slot.name, owner=slot.owner, ticket=slot.ticket)
                raise DirtySlotError(slot.name, leftover)
            self._evidence.update(slot.name, owner="", ticket=slot.ticket)
        finally:
            slot.drop_lease()
        return self._info(slot.name)

    def keep(self, slot: Slot, why: str) -> SlotInfo:
        self._evidence.update(slot.name, owner=slot.owner, ticket=slot.ticket, why=why)
        slot.drop_lease()
        return self._info(slot.name)

    def note_writer(self, slot: Slot, pgid: int) -> None:
        self._writers.note(slot.path, pgid)

    def forget_writer(self, slot: Slot, pgid: int) -> None:
        self._writers.forget(slot.path, pgid)

    def _hand_over(self, claim: Claim, held: Held, work: SavedWork | None) -> Slot:
        self._evidence.update(claim.name, owner=claim.owner, ticket=claim.ticket, at=claim.at)
        slot = Slot(self, claim, held)
        path = claim.path
        if work is not None:
            try:
                self._saves.restore(path, work)
                self._point("resume.restored")
            except BaseException:
                held.release()
                raise
            slot.saved = (work,)
            slot.restored = True
        return slot

    def _claim(self, at: str, *, fresh: bool) -> tuple[str, Held]:
        reasons: list[str] = []
        with self._leases.acquire("pool", 1, timeout=self._lock_wait_s):
            names = self._names(self._root)
            ranked = sorted(names, key=lambda name: (fresh and bool(self._evidence.read(name).get("ticket")), name))
            for name in ranked:
                held = self._leases.try_claim(self._lease(name), label=name)
                if held is None:
                    reasons.append(f"{name} is acquired")
                    continue
                evidence = self._evidence.read(name)
                if evidence.get("suspect"):
                    held.release()
                    reasons.append(f"{name} waits for a person: {evidence.get('why', 'suspect')}")
                    continue
                files = self._files(self._path(name))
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
            if len(self._names(self._root)) >= self._max_slots:
                raise NoFreeSlotError(["the pool is full"])
            return self._make_locked(at)

    def _make_locked(self, at: str) -> tuple[str, Held]:
        free = self._disk_free(self._repo)
        if free < self._min_free_gb:
            raise DiskLowError(free, self._min_free_gb)
        number = 1 + max(
            (int(name.removeprefix(_NAME_PREFIX)) for name in (*self._names(self._root), *self._names(self._broken_root))), default=0
        )
        name = f"{_NAME_PREFIX}{number}"
        held = self._leases.try_claim(self._lease(name), label=name)
        if held is None:
            raise NoFreeSlotError([f"{name} was taken"])
        self._ignore_state()
        self._root.mkdir(parents=True, exist_ok=True)
        self._git.run(self._repo, "worktree", "add", "-q", "--detach", str(self._path(name)), at)
        return name, held

    def _place(self, name: str, path: Path, at: str) -> None:
        self._writers.stop(path)
        self._git.run(path, "checkout", "-q", "-f", "--detach", at)
        self._git.run(path, "clean", "-fdq")
        left = self._files(path)
        if left:
            self._evidence.update(name, owner="")
            raise DirtySlotError(name, left)

    def _ready(self, name: str, path: Path, at: str) -> None:
        digest = self._digest(path)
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
        if self._files(path):
            why = "readiness left files behind"
            raise _ReplaceError(why)

    def _blame(self, name: str, step: str, outcome: Check, at: str) -> None:
        if outcome.kind == "environment":
            raise EnvironmentUnavailableError(step, outcome.output)
        if outcome.kind == "repo":
            raise RepoNotReadyError(step, outcome.output)
        if outcome.kind == "slot":
            self._guard_breaker(self._clock())
            why = f"{step}: {outcome.output[-200:]}"
            raise _ReplaceError(why)
        if self._pinned or not self._preparer.probe:
            self._evidence.update(name, suspect=True, why=f"{step} failed: {outcome.output[-200:]}")
            why = f"{step} failed and nobody can tell whose fault it is"
            raise NeedsPersonError(name, why)
        verdict = self.probe(at)
        if not verdict.ok:
            raise RepoNotReadyError(verdict.step, verdict.output)
        self._guard_breaker(self._clock())
        why = f"{step} fails here and passes in a fresh checkout: {outcome.output[-200:]}"
        raise _ReplaceError(why)

    def _guard_breaker(self, now: float) -> None:
        recent = [stamp for stamp in self._breaker() if now - stamp < self._breaker_window_s]
        if len(recent) >= self._breaker_limit:
            raise PoolUnstableError(len(recent), self._breaker_window_s)

    def _breaker(self) -> list[float]:
        return [float(str(stamp)) for stamp in self._read_list(self._state / "breaker.json")]

    def _retire_held(self, name: str, why: str) -> None:
        now = self._clock()
        self._guard_breaker(now)
        path = self._path(name)
        self._writers.stop(path)
        with self._leases.acquire("pool", 1, timeout=self._lock_wait_s):
            self._make_room()
            self._broken_root.mkdir(parents=True, exist_ok=True)
            self._git.run(self._repo, "worktree", "move", str(path), str(self._broken_root / name))
            self._point("retire.moved")
        self._evidence.update(name, why=why, owner="")
        self._write_json(self._state / "breaker.json", [*self._breaker(), now])

    def _make_room(self) -> None:
        kept = self._names(self._broken_root)
        while len(kept) >= self._max_broken:
            for name in kept:
                if not self._files(self._broken_root / name):
                    self._git.run(self._repo, "worktree", "remove", "--force", str(self._broken_root / name))
                    self._evidence.clear(name)
                    break
            else:
                raise BrokenLimitError(kept)
            kept = self._names(self._broken_root)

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
        if name not in self._names(self._root):
            reasons = [f"{name} does not exist"]
            raise NoFreeSlotError(reasons)
        held = self._leases.try_claim(self._lease(name), label="operator")
        if held is None:
            raise NoFreeSlotError([f"{name} is acquired"])
        return held

    def _clean(self, path: Path, *, nested: bool = False) -> None:
        self._git.run(path, "reset", "-q", "--hard")
        self._git.run(path, "clean", "-ffdq" if nested else "-fdq")

    def _files(self, path: Path) -> tuple[str, ...]:
        raw = self._git.out(path, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0")
        found: list[str] = []
        skip = False
        for entry in raw:
            if skip:
                skip = False
                continue
            if len(entry) < _MIN_ENTRY:
                continue
            found.append(entry[3:])
            skip = entry[0] in "RC"
        return tuple(found)

    def _digest(self, path: Path) -> str:
        parts = [
            (str(hit.relative_to(path)), content_digest.digest_file(hit))
            for pattern in self._preparer.inputs
            for hit in sorted(path.glob(pattern))
            if hit.is_file()
        ]
        return content_digest.digest(parts)

    def _info(self, name: str, *, held: bool = False) -> SlotInfo:
        path = self._path(name)
        evidence = self._evidence.read(name)
        files = self._files(path)
        owner = str(evidence.get("owner", ""))
        ticket = str(evidence.get("ticket", ""))
        why = str(evidence.get("why", ""))
        busy = False
        if not held:
            probe = self._leases.try_claim(self._lease(name), label="peek")
            busy = probe is None
            if probe is not None:
                probe.release()
        if evidence.get("suspect"):
            return SlotInfo(name, path, "broken", owner, ticket, files, why)
        if busy:
            return SlotInfo(name, path, "acquired", owner, ticket, files, why)
        if files:
            return SlotInfo(name, path, "dirty", owner, ticket, files, why)
        prepared = evidence.get("inputs") == self._digest(path) and "inputs" in evidence
        return SlotInfo(name, path, "ready" if prepared else "unprepared", owner, ticket, (), why)

    def _broken_info(self, name: str) -> SlotInfo:
        return SlotInfo(
            name,
            self._broken_root / name,
            "broken",
            why=str(self._evidence.read(name).get("why", "")),
            files=self._files(self._broken_root / name),
        )

    def _names(self, root: Path) -> list[str]:
        if not root.is_dir():
            return []
        return sorted(
            (
                entry.name
                for entry in root.iterdir()
                if entry.is_dir() and entry.name.startswith(_NAME_PREFIX) and entry.name.removeprefix(_NAME_PREFIX).isdigit()
            ),
            key=lambda name: int(name.removeprefix(_NAME_PREFIX)),
        )

    def _path(self, name: str) -> Path:
        return self._root / name

    @staticmethod
    def _lease(name: str) -> str:
        return f"slot:{name}"

    def _ignore_state(self) -> None:
        exclude = Path(self._git.out(self._repo, "rev-parse", "--git-path", "info/exclude").strip())
        exclude = exclude if exclude.is_absolute() else self._repo / exclude
        exclude.parent.mkdir(parents=True, exist_ok=True)
        current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if ".yose/" not in current.splitlines():
            exclude.write_text(f"{current}{'' if current.endswith(chr(10)) or not current else chr(10)}.yose/\n", encoding="utf-8")

    def _finished_tickets(self) -> frozenset[str]:
        return frozenset(str(item) for item in self._read_list(self._state / "finished.json"))

    @staticmethod
    def _read_list(path: Path) -> list[object]:
        try:
            found: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return list(cast("list[object]", found)) if isinstance(found, list) else []

    @staticmethod
    def _read_map(path: Path) -> dict[str, object]:
        try:
            found: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return dict(cast("dict[str, object]", found)) if isinstance(found, dict) else {}

    @staticmethod
    def _write_json(path: Path, value: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_name(f"{path.name}.tmp")
        scratch.write_text(json.dumps(value), encoding="utf-8")
        scratch.replace(path)
