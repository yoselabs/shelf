from __future__ import annotations

import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

from any_slot.errors import SaveFailedError, StateDamagedError
from any_slot.model import SavedWork

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from any_slot.git import Git

__all__ = ["Saves", "check_label"]

_ZERO = "0" * 40
_PREFIX = "refs/yose/saved"
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_NONE = "-"
_FIELDS = 3
_REQUIRED = ("ticket", "run", "kind", "base", "created")


def check_label(label: str) -> str:
    if not _LABEL.fullmatch(label):
        message = f"{label!r}: use letters, digits, '.', '_' and '-', at most 64, starting with a letter or digit"
        raise ValueError(message)
    return label


class Saves:
    def __init__(self, git: Git, repo: Path, finished: Callable[[], frozenset[str]], clock: Callable[[], float] = time.time) -> None:
        self._git = git
        self._repo = repo
        self._finished = finished
        self._clock = clock

    def write(self, path: Path, *, ticket: str, run: str, kind: str, also_save: Sequence[str] = ()) -> SavedWork:
        head = self._git.out(path, "rev-parse", "HEAD").strip()
        branch = self._git.attempt(path, "symbolic-ref", "-q", "HEAD").stdout.strip()
        try:
            index_tree = self._git.out(path, "write-tree").strip()
        except subprocess.CalledProcessError as exc:
            why = f"unmerged paths: {exc.stderr.strip()[:200]}"
            raise SaveFailedError(why) from exc
        try:
            work_tree = self._work_tree(path, head, also_save)
        except subprocess.CalledProcessError as exc:
            raise SaveFailedError(exc.stderr.strip()[:200]) from exc
        created = self._clock()
        label = ticket or _NONE
        lines = (
            f"saved: ticket {label} run {run}",
            "",
            f"ticket: {label}",
            f"run: {run}",
            f"kind: {kind}",
            f"base: {head}",
            f"head: {branch}",
            f"created: {created}",
        )
        message = "\n".join(lines) + "\n"
        try:
            index_commit = self._git.out(path, "commit-tree", index_tree, "-p", head, "-m", "index").strip()
            snapshot = self._git.out(path, "commit-tree", work_tree, "-p", head, "-p", index_commit, "-m", message).strip()
            ref = self._take_ref(ticket, run, snapshot)
        except subprocess.CalledProcessError as exc:
            raise SaveFailedError(exc.stderr.strip()[:200]) from exc
        return SavedWork(ref, ticket, run, kind, head, created, ticket in self._finished())

    def branch(self, path: Path, work: SavedWork, name: str) -> None:
        tree = self._git.out(path, "rev-parse", f"{work.ref}^{{tree}}").strip()
        plain = self._git.out(path, "commit-tree", tree, "-p", work.base, "-m", f"Left by run {work.run} ({work.kind})").strip()
        self._git.run(path, "update-ref", f"refs/heads/{name}", plain)

    def restore(self, path: Path, work: SavedWork) -> None:
        snapshot = self._git.out(path, "rev-parse", work.ref).strip()
        head = self._git.out(path, "rev-parse", f"{snapshot}^1").strip()
        index_commit = self._git.out(path, "rev-parse", f"{snapshot}^2").strip()
        branch = self._facts(path, snapshot).get("head", "")
        self._git.run(path, "checkout", "-q", "-f", "--detach", snapshot)
        self._git.run(path, "reset", "-q", "--soft", head)
        self._git.run(path, "read-tree", index_commit)
        if branch and self._git.attempt(path, "rev-parse", "-q", "--verify", branch).stdout.strip() == head:
            self._git.run(path, "symbolic-ref", "HEAD", branch)

    def listing(self) -> tuple[SavedWork, ...]:
        raw = self._git.out(self._repo, "for-each-ref", "--format=%(refname)%1f%(objectname)%1f%(contents)%1e", _PREFIX)
        done = self._finished()
        records = [record.strip("\n").split("\x1f") for record in raw.split("\x1e") if record.strip()]
        found = [self._work(fields, done) for fields in records]
        return tuple(sorted(found, key=lambda work: (work.created, work.ref)))

    @staticmethod
    def _work(fields: list[str], done: frozenset[str]) -> SavedWork:
        ref = fields[0]
        facts = _trailers(fields[2]) if len(fields) == _FIELDS else {}
        missing = [key for key in _REQUIRED if key not in facts]
        if missing:
            raise StateDamagedError(ref, f"missing {', '.join(missing)}")
        try:
            created = float(facts["created"])
        except ValueError as exc:
            raise StateDamagedError(ref, "created is not a number") from exc
        ticket = "" if facts["ticket"] == _NONE else facts["ticket"]
        return SavedWork(ref, ticket, facts["run"], facts["kind"], facts["base"], created, ticket in done)

    def delete(self, ref: str) -> None:
        if ref.startswith(_PREFIX + "/"):
            self._git.run(self._repo, "update-ref", "-d", ref)

    def _facts(self, path: Path, snapshot: str) -> dict[str, str]:
        return _trailers(self._git.out(path, "log", "-1", "--format=%B", snapshot))

    def _take_ref(self, ticket: str, run: str, snapshot: str) -> str:
        folder = f"{_PREFIX}/{ticket or _NONE}/{check_label(run)}"
        number = len(self._git.out(self._repo, "for-each-ref", "--format=%(refname)", folder).split()) + 1
        while True:
            ref = f"{folder}/{number}"
            if self._git.attempt(self._repo, "update-ref", ref, snapshot, _ZERO).returncode == 0:
                return ref
            number += 1

    def _work_tree(self, path: Path, head: str, also_save: Sequence[str]) -> str:
        with tempfile.TemporaryDirectory() as scratch:
            index = str(Path(scratch) / "index")
            self._git.run(path, "read-tree", head, index=index)
            self._git.run(path, "add", "-A", index=index)
            for pattern in also_save:
                self._git.attempt(path, "add", "-f", "--", f":(glob){pattern}", index=index)
            self._flatten(path, head, index)
            return self._git.out(path, "write-tree", index=index).strip()

    def _flatten(self, path: Path, head: str, index: str) -> None:
        added = self._git.out(path, "diff", "--cached", "--raw", "-z", "--no-renames", "--diff-filter=A", head, index=index).split("\0")
        for meta, name in zip(added[::2], added[1::2], strict=False):
            if meta.split()[1] != "160000":
                continue
            files = self._git.out(path / name, "ls-files", "-co", "--exclude-standard", "-z")
            self._git.run(path, "rm", "-q", "-f", "--cached", "--", name, index=index)
            paths = "".join(f"{name}/{item}\0" for item in files.split("\0") if item)
            self._git.run(path, "update-index", "--add", "-z", "--stdin", stdin=paths, index=index)


def _trailers(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, value = line.partition(": ")
        if sep and key in {"ticket", "run", "kind", "base", "head", "created"}:
            found[key] = value
    return found
