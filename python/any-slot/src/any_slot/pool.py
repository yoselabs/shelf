"""A pool of reusable git checkouts (slots) with a lifecycle the pool enforces.

States: ``ready`` (clean, prepared, checked), ``acquired`` (leased to one run), ``dirty`` (a run left uncommitted files; cannot be
acquired until resolved), ``broken`` (set aside, never reused).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self

from any_lease import Held, Leases

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

type State = Literal["ready", "acquired", "dirty", "broken"]
type Command = tuple[str, ...]
type Run = Callable[[Command, Path], tuple[int, str]]
type Leftovers = Literal["refuse", "park", "discard", "leave"]

_BROKEN = ".broken"


class NoFreeSlotError(Exception):
    def __init__(self, dirty: tuple[SlotInfo, ...] = ()) -> None:
        super().__init__(f"no free slot ({len(dirty)} dirty)")
        self.dirty = dirty


class DirtySlotError(Exception):
    def __init__(self, name: str, files: tuple[str, ...]) -> None:
        super().__init__(f"{name} has uncommitted files: {', '.join(files[:10])}")
        self.name = name
        self.files = files


class RepoNotReadyError(Exception):
    """A brand-new checkout of the base commit fails the readiness command too: the repository is at fault, not a slot."""

    def __init__(self, step: str, output: str) -> None:
        super().__init__(f"the base commit is not ready ({step} failed in a fresh checkout); no slot was marked broken")
        self.step = step
        self.output = output


class BrokenLimitError(Exception):
    def __init__(self, kept: tuple[str, ...]) -> None:
        super().__init__(f"{len(kept)} broken slots with unsaved work are kept ({', '.join(kept)}); inspect and remove them by hand")
        self.kept = kept


class SlotPrepareError(Exception):
    def __init__(self, name: str, step: str, output: str) -> None:
        super().__init__(f"{name}: {step} failed")
        self.name = name
        self.step = step
        self.output = output


@dataclass(frozen=True, slots=True)
class SlotInfo:
    name: str
    path: Path
    state: State
    files: tuple[str, ...] = ()
    why: str = ""
    run: str = ""


class Lease:
    def __init__(self, pool: Pool, name: str, path: Path, label: str, held: Held) -> None:
        self.name = name
        self.path = path
        self.label = label
        self._pool = pool
        self._held = held

    def release(self, leftovers: Leftovers = "refuse") -> SlotInfo:
        """Give the slot back. A slot with uncommitted files is refused unless ``leftovers`` says what to do with them."""
        return self._pool._release(self, leftovers)  # noqa: SLF001

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc: object, *_: object) -> None:
        if self._held is None:
            return
        self.release("park" if exc else "refuse")


def _run(argv: Command, cwd: Path) -> tuple[int, str]:
    done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    return done.returncode, (done.stdout + done.stderr)[-4000:]


class Pool:
    """``repo`` is the main checkout, ``root`` holds the slots, ``state`` holds claims and per-slot records."""

    def __init__(
        self,
        repo: Path,
        *,
        base: str = "origin/main",
        root: Path | None = None,
        state: Path | None = None,
        max_slots: int = 1,
        prepare: Command | None = None,
        ready: Command | None = None,
        max_broken: int = 3,
        inputs: Sequence[str] = (),
        run: Run = _run,
    ) -> None:
        self.repo = repo.resolve()
        self.base = base
        self.root = (root or self.repo / ".yose" / "slots").resolve()
        self._state = (state or self.repo / ".yose" / "slot-state").resolve()
        self.max_slots = max_slots
        self._prepare = prepare
        self._ready = ready
        self.max_broken = max_broken
        self._inputs = tuple(inputs)
        self._run = run
        self._state.mkdir(parents=True, exist_ok=True)
        self._leases = Leases(self._state / "leases")

    # --- read -------------------------------------------------------------------------------------------------------------
    def list(self) -> tuple[SlotInfo, ...]:
        return tuple(self._info(name) for name in self._names())

    def _names(self) -> list[str]:
        return sorted(p.stem for p in self._state.glob("slot-*.json"))

    def _info(self, name: str) -> SlotInfo:
        rec = self._read(name)
        path = self.root / name
        state: State = rec.get("state", "dirty")
        if state == "broken":
            return SlotInfo(name, path, "broken", why=rec.get("why", ""))
        if self._leases.probe_claim(f"slot/{name}").held:
            return SlotInfo(name, path, "acquired", run=rec.get("run", ""))
        if state == "acquired":  # the holder died without releasing
            files = self._files(path)
            return SlotInfo(name, path, "dirty" if files else "ready", files, run=rec.get("run", ""))
        if state == "dirty":
            files = self._files(path)
            return SlotInfo(name, path, "dirty" if files else "ready", files, run=rec.get("run", ""))
        return SlotInfo(name, path, state, run=rec.get("run", ""))

    # --- create -----------------------------------------------------------------------------------------------------------
    def create(self, count: int = 1) -> tuple[SlotInfo, ...]:
        """Make ``count`` new slots, each prepared and checked. Raises ``SlotPrepareError`` if one cannot be made ready."""
        made = []
        for _ in range(count):
            if self._live() >= self.max_slots:
                break
            made.append(self._create_one())
        return tuple(made)

    def _live(self) -> int:
        return sum(1 for n in self._names() if self._read(n).get("state") != "broken")

    def _next_name(self) -> str:
        used = {int(n.split("-")[1]) for n in self._names()}
        return f"slot-{next(i for i in range(1, len(used) + 2) if i not in used)}"

    def _create_one(self) -> SlotInfo:
        name = self._next_name()
        path = self.root / name
        self.root.mkdir(parents=True, exist_ok=True)
        self._make_room()
        try:
            self._git(self.repo, "worktree", "add", "--detach", "--force", str(path), self.base)
        except subprocess.CalledProcessError as exc:
            raise SlotPrepareError(name, "worktree add", exc.stderr) from exc
        try:
            self._make_ready(name, path)
        except SlotPrepareError as exc:
            # A brand-new checkout fails the same way: the repository is at fault. Take the slot away again, mark nothing broken.
            self._git(self.repo, "worktree", "remove", "--force", str(path))
            (self._state / f"{name}.json").unlink(missing_ok=True)
            raise RepoNotReadyError(exc.step, exc.output) from exc
        return self._info(name)

    def _make_ready(self, name: str, path: Path, *, prepare: bool = True) -> None:
        """Prepare, then run the repo's own check. One retry; a slot that still fails is not ready."""
        for attempt in (1, 2):
            failure = self._try_ready(path, prepare=prepare)
            if failure is None:
                self._write(name, {"state": "ready", "inputs": self._digest(path)})
                return
            if attempt == 2:
                raise SlotPrepareError(name, *failure)

    def _try_ready(self, path: Path, *, prepare: bool = True) -> tuple[str, str] | None:
        for step, argv in (("prepare", self._prepare if prepare else None), ("ready", self._ready)):
            if argv is None:
                continue
            code, out = self._run(argv, path)
            if code != 0:
                return step, out
        return None

    # --- acquire ----------------------------------------------------------------------------------------------------------
    def acquire(self, label: str) -> Lease:
        """Lease a ready slot to ``label``, checked out at the base commit. Makes one if the pool has room."""
        dirty: list[SlotInfo] = []
        for name in self._names():
            info = self._info(name)
            if info.state == "dirty":
                dirty.append(info)
            if info.state not in ("ready", "dirty") or (info.state == "dirty" and info.files):
                continue
            held = self._leases.try_claim(f"slot/{name}", label=label)
            if held is None:
                continue
            lease = self._enter(name, label, held)
            if lease is not None:
                return lease
        if self._live() < self.max_slots:
            info = self._create_one()
            held = self._leases.try_claim(f"slot/{info.name}", label=label)
            if held is not None:
                lease = self._enter(info.name, label, held)
                if lease is not None:
                    return lease
        raise NoFreeSlotError(tuple(d for d in dirty if d.files))

    def _enter(self, name: str, label: str, held: Held) -> Lease | None:
        """Move a claimed slot to the base commit and make sure it is ready; a slot that cannot be is retired and None returned."""
        path = self.root / name
        try:
            if not self._is_checkout(path) and not self._repair(path):
                raise RuntimeError("not a git checkout and repair failed")  # noqa: TRY301
            if self._files(path):
                held.release()
                return None
            self._git(path, "checkout", "-q", "--detach", self._commit(self.base))
            self._verified(name, path, prepare=self._read(name).get("inputs") != self._digest(path))
        except RepoNotReadyError:
            held.release()
            raise
        except (RuntimeError, OSError, subprocess.CalledProcessError, SlotPrepareError) as exc:
            held.release()
            self._retire(name, f"unusable on acquire: {str(exc)[:200]}")
            return None
        self._write(name, {"state": "acquired", "run": label, "inputs": self._read(name).get("inputs", "")})
        return Lease(self, name, path, label, held)

    # --- release / resolve ------------------------------------------------------------------------------------------------
    def _release(self, lease: Lease, leftovers: Leftovers) -> SlotInfo:
        path, name = lease.path, lease.name
        files = self._files(path)
        if files:
            match leftovers:
                case "refuse":
                    raise DirtySlotError(name, files)
                case "park":
                    self.park(path, lease.label)
                    self._reset_to_base(lease.name, path)
                case "discard":
                    self._discard(path)
                    self._reset_to_base(lease.name, path)
                case "leave":
                    self._write(name, {"state": "dirty", "run": lease.label, "why": "left by run"})
                    lease._held.release()  # noqa: SLF001
                    return self._info(name)
        self._write(name, {"state": "ready", "inputs": self._read(name).get("inputs", ""), "run": lease.label})
        lease._held.release()  # noqa: SLF001
        return self._info(name)

    def _reset_to_base(self, name: str, path: Path) -> None:
        """Leftovers are saved or gone: put the slot back on the base commit and prove it ready before it is called ready."""
        self._git(path, "checkout", "-q", "--detach", self._commit(self.base))
        self._verified(name, path)

    def resolve(self, name: str, how: Literal["park", "discard"] = "park") -> SlotInfo:
        """Clear a dirty slot: park its leftovers on a branch or discard them, then make it ready again."""
        info = self._info(name)
        if info.state == "broken":
            raise ValueError(f"{name} is broken")
        held = self._leases.try_claim(f"slot/{name}", label="resolve")
        if held is None:
            raise ValueError(f"{name} is in use")
        try:
            path = self.root / name
            if self._files(path):
                if how == "park":
                    self.park(path, info.run or name)
                else:
                    self._discard(path)
            self._reset_to_base(name, path)
            self._write(name, {"state": "ready", "inputs": self._read(name).get("inputs", "")})
        finally:
            held.release()
        return self._info(name)

    def park(self, path: Path, label: str) -> str:
        """Commit everything uncommitted in ``path`` onto ``parked/<label>`` so nothing is lost."""
        branch = f"parked/{label}"
        self._git(path, "checkout", "-q", "-B", branch)
        self._git(path, "add", "-A")
        self._git(path, "-c", "user.name=slot", "-c", "user.email=slot@localhost", "commit", "-q", "--no-verify", "-m", f"Parked: left by {label}")
        return branch

    def _discard(self, path: Path) -> None:
        self._git(path, "reset", "-q", "--hard")
        self._git(path, "clean", "-q", "-fd")

    # --- check / retire ---------------------------------------------------------------------------------------------------
    def check(self, name: str) -> SlotInfo:
        """Re-run prepare and the repo's check in a free, clean slot; a slot that fails is retired."""
        held = self._leases.try_claim(f"slot/{name}", label="check")
        if held is None:
            raise ValueError(f"{name} is in use")
        try:
            if self._files(self.root / name):
                raise DirtySlotError(name, self._files(self.root / name))
            self._verified(name, self.root / name)
        finally:
            held.release()
        return self._info(name)

    def retire(self, name: str, why: str = "retired by hand") -> SlotInfo:
        self._retire(name, why)
        return self._info(name)

    def _retire(self, name: str, why: str) -> None:
        """Set the slot aside (a git worktree move, kept for inspection) so a fresh one can take its place."""
        path = self.root / name
        if path.exists():
            aside = self.root / _BROKEN / name
            n = 1
            while aside.exists():
                n += 1
                aside = self.root / _BROKEN / f"{name}.{n}"
            aside.parent.mkdir(parents=True, exist_ok=True)
            self._git(self.repo, "worktree", "move", str(path), str(aside))
        self._write(name, {"state": "broken", "why": why})

    def _kept(self) -> list[Path]:
        return sorted((self.root / _BROKEN).glob("slot-*"), key=lambda p: p.stat().st_mtime) if (self.root / _BROKEN).is_dir() else []

    def _make_room(self) -> None:
        """Broken slots are kept up to ``max_broken``. Clean ones are removed oldest first; one with unsaved work is never deleted."""
        kept = self._kept()
        for aside in kept:
            if len(kept) < self.max_broken:
                break
            if not self._files(aside) and subprocess.run(
                ("git", "worktree", "remove", str(aside)), cwd=self.repo, capture_output=True, check=False
            ).returncode == 0:
                kept = self._kept()
        if len(kept) >= self.max_broken:
            raise BrokenLimitError(tuple(p.name for p in kept))

    def _verified(self, name: str, path: Path, *, prepare: bool = True) -> None:
        """Run prepare and the readiness command. On failure tell the slot from the base commit before blaming either."""
        try:
            self._make_ready(name, path, prepare=prepare)
        except SlotPrepareError as exc:
            failure = self._probe_base()
            if failure is not None:
                self._write(name, {"state": "ready", "inputs": "", "why": "base commit not ready"})
                raise RepoNotReadyError(*failure) from exc
            self._retire(name, f"{exc.step} failed here but passes in a fresh checkout")
            raise

    def _probe_base(self) -> tuple[str, str] | None:
        """Try the readiness command in a throwaway checkout of the base commit; None means it passes there."""
        probe = self.root / ".probe"
        if probe.exists():
            subprocess.run(("git", "worktree", "remove", "--force", str(probe)), cwd=self.repo, capture_output=True, check=False)
        self.root.mkdir(parents=True, exist_ok=True)
        self._git(self.repo, "worktree", "add", "--detach", "--force", str(probe), self.base)
        try:
            return self._try_ready(probe)
        finally:
            self._git(self.repo, "worktree", "remove", "--force", str(probe))

    # --- git helpers ------------------------------------------------------------------------------------------------------
    def _git(self, cwd: Path, *args: str) -> str:
        done = subprocess.run(("git", *args), cwd=cwd, capture_output=True, text=True, check=True)
        return done.stdout

    def _commit(self, ref: str) -> str:
        return self._git(self.repo, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()

    def _is_checkout(self, path: Path) -> bool:
        if not path.is_dir():
            return False
        done = subprocess.run(("git", "rev-parse", "--show-toplevel"), cwd=path, capture_output=True, text=True, check=False)
        return done.returncode == 0 and Path(done.stdout.strip()).resolve() == path.resolve()

    def _repair(self, path: Path) -> bool:
        subprocess.run(("git", "worktree", "repair", str(path)), cwd=self.repo, capture_output=True, check=False)
        return self._is_checkout(path)

    def _files(self, path: Path) -> tuple[str, ...]:
        if not self._is_checkout(path):
            return ()
        out = self._git(path, "status", "--porcelain", "--untracked-files=all")
        return tuple(line[3:] for line in out.splitlines())

    def _digest(self, path: Path) -> str:
        h = hashlib.sha256()
        for rel in self._inputs:
            f = path / rel
            h.update(rel.encode() + b"\0" + (f.read_bytes() if f.is_file() else b"") + b"\0")
        return h.hexdigest()

    # --- records ----------------------------------------------------------------------------------------------------------
    def _read(self, name: str) -> dict[str, str]:
        f = self._state / f"{name}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}

    def _write(self, name: str, rec: dict[str, str]) -> None:
        tmp = self._state / f"{name}.json.tmp"
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        tmp.replace(self._state / f"{name}.json")
