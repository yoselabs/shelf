"""``Bd``: every bd verb a driver needs, as typed methods. Every call is ``bd --actor <who> <args> --json``."""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING

from child_env import find

from beads_client.classify import LOCKED, PUSH_REJECTED, error_of, loads
from beads_client.closing import CloseResult, close_owned
from beads_client.errors import BdError, malformed, version_mismatch
from beads_client.records import Bead, Comment, NewBead, Revision, beads_of, comments_of, revisions_of
from beads_client.runner import BdRun, Runner, subprocess_runner

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

_NO_ENV: Mapping[str, str] = MappingProxyType({})
TESTED_FROM = (1, 3, 1)
TESTED_BELOW = (1, 4, 0)


_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[tuple[str, str, str], threading.Lock] = {}  # one per (checkout, bead, key) ever asked: a handful per run


@dataclass(frozen=True)
class SyncResult:
    """`bd sync` outcome: 0 synced, 1 error or rejected push, 2 merge conflict, 3 retries exhausted, 4 stuck."""

    code: int
    text: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def _version_tuple(text: str) -> tuple[int, ...]:
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in m.groups()) if m else ()


class Bd:
    def __init__(
        self,
        actor: str,
        cwd: str | None = None,
        *,
        exe: str = "",
        env: Mapping[str, str] = _NO_ENV,
        timeout: float | None = None,
        run: Runner | None = None,
        lock_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.actor, self.cwd, self.timeout = actor, cwd, timeout
        self._env = env
        self.exe = exe or str(find("bd", env).path)  # raises child_env.NotFound: a bare "bd" would search the ambient PATH
        self._run: Runner = run or (lambda argv, where: subprocess_runner(argv, where, timeout, env))
        self._lock_retries, self._sleep = lock_retries, sleep

    def at(self, cwd: str) -> Bd:
        return Bd(
            self.actor,
            cwd,
            exe=self.exe,
            env=self._env,
            timeout=self.timeout,
            run=self._run,
            lock_retries=self._lock_retries,
            sleep=self._sleep,
        )

    # ---- process -----------------------------------------------------------------------------------------------------

    def call(self, *args: str) -> BdRun:
        """Run bd, retrying a Dolt lock refusal with a short backoff. Never raises."""
        argv = [self.exe, "--actor", self.actor, *args, "--json"]
        r = self._run(argv, self.cwd)
        for attempt in range(self._lock_retries):
            if r.code == 0 or not LOCKED.search(r.err + r.out):
                break
            self._sleep(0.2 * 2**attempt)
            r = self._run(argv, self.cwd)
        return r

    def _must(self, *args: str) -> BdRun:
        r = self.call(*args)
        if r.code != 0:
            raise error_of(r)
        return r

    # ---- version -----------------------------------------------------------------------------------------------------

    def version(self) -> str:
        data = loads(self._must("version").out)
        v = data.get("version") if isinstance(data, dict) else None
        if not isinstance(v, str):
            msg = "bd version answered without a version"
            raise malformed(msg)
        return v

    def check_version(self) -> str:
        """The bd version, or BdError("version") when it is outside the range this client was tested against."""
        v = self.version()
        t = _version_tuple(v)
        if not t or not TESTED_FROM <= t < TESTED_BELOW:
            low, high = ".".join(map(str, TESTED_FROM)), ".".join(map(str, TESTED_BELOW))
            msg = f"bd {v} is outside the tested range >={low},<{high}"
            raise version_mismatch(msg)
        return v

    # ---- reads -------------------------------------------------------------------------------------------------------

    def show(self, bead: str) -> Bead | None:
        """The bead; None only when bd says it does not exist. A bd that could not be asked raises."""
        r = self.call("show", bead)
        if r.code != 0:
            err = error_of(r)
            if err.kind == "not_found":
                return None
            raise err
        found = beads_of(loads(r.out), r.out)
        if len(found) != 1 or found[0].id != bead:
            msg = f"bd show {bead!r} must return exactly one matching record; received {[row.id for row in found]!r}"
            raise malformed(msg)
        return found[0]

    def comments(self, bead: str) -> list[Comment]:
        r = self._must("comments", bead)
        return comments_of(loads(r.out), r.out)

    def find(self, status: str = "", label: str = "", *, include_closed: bool = False, external_ref: str = "") -> list[Bead]:
        """The beads matching every filter given; ``external_ref`` is bd's exact match on the key a bead is held under."""
        a = ["list", "-n", "0"]
        if include_closed:
            a.append("--all")
        if status:
            a += ["--status", status]
        if label:
            a += ["--label", label]
        if external_ref:
            a += ["--external-ref", external_ref]
        return self._beads(self._must(*a).out)

    def history(self, bead: str) -> list[Revision]:
        """The states the bead's text and status went through, oldest first, from bd's record of each database commit."""
        r = self._must("history", bead)
        return revisions_of(loads(r.out), r.out)

    def ready(self, label: str = "") -> list[Bead]:
        return self._beads(self._must("ready", "-n", "0", *(["--label", label] if label else [])).out)

    @staticmethod
    def _beads(text: str) -> list[Bead]:
        # list/ready can print nothing when there are no rows
        return [] if not text.strip() else beads_of(loads(text), text)

    # ---- writes ------------------------------------------------------------------------------------------------------

    def create(self, new: NewBead) -> str:
        made = loads(self._must(*create_argv(new)).out)
        if not isinstance(made, dict) or not isinstance(made.get("id"), str) or not made["id"]:
            msg = "bd create answered without an id"
            raise malformed(msg)
        return made["id"]

    def create_with_sections(self, new: NewBead, filler: Callable[[str], str]) -> str:
        """create; when bd's lint refuses the body for missing sections, append each as ``## Heading`` with ``filler(heading)``
        under it and try once more. The wording of the filler is the caller's."""
        try:
            return self.create(new)
        except BdError as e:
            if e.kind != "lint" or not e.missing_sections or not new.description:
                raise
            need = e.missing_sections
        have = {h.lower() for h in re.findall(r"^##\s*(.+?)\s*$", new.description, re.MULTILINE)}
        add = [f"## {h}\n{filler(h)}" for h in need if h.lower() not in have]
        body = new.description.rstrip() + ("\n\n" + "\n\n".join(add) if add else "")
        return self.create(replace(new, description=body))

    def update(
        self,
        bead: str,
        *,
        status: str | None = None,
        title: str | None = None,
        assignee: str | None = None,
        description: str | None = None,
        acceptance: str | None = None,
        notes: str | None = None,
        metadata: Mapping[str, object] | None = None,
        set_metadata: Mapping[str, str] | None = None,
        unset_metadata: Sequence[str] = (),
        if_assignee: str | None = None,
        if_status: str | None = None,
    ) -> None:
        """Change fields; None leaves one alone (assignee "" clears it). ``if_assignee``/``if_status`` fence the write: bd
        compares and writes atomically, and a stale fence raises BdError("precondition") with nothing written.
        ``if_assignee=""`` requires the bead to be unassigned."""
        a = ["update", bead]
        for flag, val in (
            ("--status", status),
            ("--if-assignee", if_assignee),
            ("--if-status", if_status),
            ("--assignee", assignee),
            ("--title", title),
            ("--description", description),
            ("--acceptance", acceptance),
            ("--notes", notes),
        ):
            if val is not None:
                a += [flag, val]
        if metadata is not None:
            a += ["--metadata", json.dumps(dict(metadata))]
        for k, v in (set_metadata or {}).items():
            a += ["--set-metadata", f"{k}={v}"]
        for k in unset_metadata:
            a += ["--unset-metadata", k]
        self._must(*a)

    def claim(self, bead: str) -> bool:
        """Atomically take the bead (idempotent for its own holder). False when someone else holds it; other failures raise."""
        r = self.call("update", bead, "--claim")
        if r.code == 0:
            return True
        err = error_of(r)
        if err.kind in ("not_claimable", "precondition"):
            return False
        raise err

    def unclaim(self, bead: str, *, if_assignee: str | None = None) -> bool:
        """Release the caller's own claim. False when the bead is not the caller's (or the fence is stale); other failures raise."""
        return self._release(bead, *(["--if-assignee", if_assignee] if if_assignee is not None else []))

    def evict(self, bead: str) -> bool:
        """Release a claim whoever holds it (``bd unclaim --force``): coordinate with the holder first, its claim may be live."""
        return self._release(bead, "--force")

    def _release(self, bead: str, *flags: str) -> bool:
        r = self.call("unclaim", bead, *flags)
        if r.code == 0:
            return True
        err = error_of(r)
        if err.kind in ("precondition", "not_claimable"):
            return False
        raise err

    def reclaim(self, older_than: str = "", *, ids: Sequence[str] = (), labels: Sequence[str] = ()) -> list[str]:
        """Revert in_progress beads whose lease expired (more than ``older_than`` ago, e.g. "10m") back to open. -> their ids.
        Covers the leases this replica granted."""
        return self._reclaim(older_than, ids, labels)

    def reclaim_foreign(self, older_than: str = "", *, ids: Sequence[str] = (), labels: Sequence[str] = ()) -> list[str]:
        """``reclaim`` for the leases other replicas granted (``bd reclaim --any-replica``): only when that replica is gone for good."""
        return self._reclaim(older_than, ids, labels, "--any-replica")

    def _reclaim(self, older_than: str, ids: Sequence[str], labels: Sequence[str], *flags: str) -> list[str]:
        a = ["reclaim"]
        if older_than:
            a += ["--older-than", older_than]
        for i in ids:
            a += ["--id", i]
        for lab in labels:
            a += ["--label", lab]
        data = loads(self._must(*a, *flags).out)
        rows = data.get("reclaimed") if isinstance(data, dict) else None
        if not isinstance(data, dict) or not (rows is None or isinstance(rows, list)):
            msg = "bd reclaim answered with an unexpected shape"
            raise malformed(msg)
        return [r["id"] if isinstance(r, dict) else str(r) for r in rows or []]

    def heartbeat(self, bead: str) -> None:
        """Refresh the caller's lease on a bead it holds in_progress; raises once the lease was reclaimed or the bead closed."""
        self._must("heartbeat", bead)

    def close(self, bead: str, reason: str, *, if_assignee: str | None = None, if_status: str | None = None) -> None:
        # bd close has no fence and bd update sets no close reason: fence with a same-value update, then close. The two calls are
        # not atomic: a write landing between them is closed over.
        self._fence_first(bead, if_assignee, if_status)
        self._must("close", bead, "--reason", reason)

    def close_owned(self, bead: str, reason: str, *, if_assignee: str) -> CloseResult:
        """Close a bead this caller holds: see ``closing.close_owned``. Ordinary refusals are a ``CloseResult``; others raise."""
        return close_owned(self, bead, reason, if_assignee)

    def force_close(self, bead: str, reason: str, *, if_assignee: str | None = None, if_status: str | None = None) -> None:
        """``close`` over bd's refusal to let a caller close a bead another actor holds (``bd close --force``; it also closes over open
        blockers). Pass the fences of the state you read: they keep the force from closing a bead that changed since."""
        self._fence_first(bead, if_assignee, if_status)
        self._must("close", bead, "--reason", reason, "--force")

    def reopen(self, bead: str, *, if_assignee: str | None = None) -> None:
        """Set a closed bead back to open (bd clears its close time). Atomic: bd compares ``closed`` and writes in one call, so a
        bead that is not closed raises BdError("precondition") with nothing written. ``if_assignee`` fences the holder too."""
        self.update(bead, status="open", if_status="closed", if_assignee=if_assignee)

    def _fence_first(self, bead: str, if_assignee: str | None, if_status: str | None) -> None:
        if if_status is not None:
            self.update(bead, status=if_status, if_status=if_status, if_assignee=if_assignee)
        elif if_assignee is not None:
            self.update(bead, assignee=if_assignee, if_assignee=if_assignee)

    def add_dep(self, bead: str, depends_on: str, dep_type: str = "") -> None:
        """``bead`` depends on ``depends_on`` (bd's default type is blocks). An existing edge of another type raises."""
        self._dep("add", bead, depends_on, "added", *(["--type", dep_type] if dep_type else []))

    def remove_dep(self, bead: str, depends_on: str) -> None:
        """Remove the edge; removing an absent edge is not an error in bd."""
        self._dep("remove", bead, depends_on, "removed")

    def _dep(self, verb: str, bead: str, depends_on: str, done: str, *extra: str) -> None:
        said = loads(self._must("dep", verb, bead, depends_on, *extra).out)
        if not isinstance(said, dict) or said.get("status") != done:
            msg = f"bd dep {verb} did not answer {done!r}"
            raise malformed(msg)

    def comment(self, bead: str, text: str) -> None:
        self._must("comments", "add", bead, text)

    def comment_once(self, bead: str, text: str, *, key: str | None = None) -> Comment:
        """Post `text` on `bead` at most once, and return THE comment that carries it, posted now or already there.

        A comment is the same one when its text equals `text` (surrounding whitespace aside): the body is posted as given, with
        nothing added to it. Put what makes the comment yours into the text (the timed-out attempt's id, say). Before posting, the bead's
        comments are read and a match is returned. When the post fails or its answer is lost (an ambiguous delivery), they are read
        back: a match means it landed and is returned, no match means nothing was written and the original error is raised (a retry
        is safe). Calls for one (bead, text) in this process are serialized, so concurrent callers share one post.

        `key` is for a body that cannot be identical between attempts: it is appended as a last line ``[comment-key: <key>]`` and a
        comment with that line counts as the one, whatever else its text says. bd comments have no metadata field, so a key
        has to live in the body.

        Across processes it is read-then-post: two racing the same comment can both post (bd has no atomic keyed insert)."""
        if key is not None and (not key.strip() or any(c in key for c in "[]\n")):
            msg = "a comment key must be a non-empty single line without brackets"
            raise ValueError(msg)
        marker = f"[comment-key: {key}]" if key is not None else ""
        body = f"{text.rstrip()}\n\n{marker}" if marker else text
        with self._comment_lock(bead, marker or text.strip()):
            found = self._comment_with(bead, marker, text)
            if found is not None:
                return found
            try:
                self._must("comments", "add", bead, body)
            except BdError as first:
                try:
                    landed = self._comment_with(bead, marker, text)  # the answer was lost, or the write failed: only the tracker knows
                except BdError:
                    raise first from None  # the tracker cannot be read either: say what the post said, the outcome is unknown
                if landed is None:
                    raise
                return landed
            posted = self._comment_with(bead, marker, text)
            if posted is None:
                msg = f"bd accepted the comment on {bead!r} but it is not among its comments"
                raise malformed(msg)
            return posted

    def _comment_with(self, bead: str, marker: str, text: str) -> Comment | None:
        return next((c for c in self.comments(bead) if (marker in c.text if marker else c.text.strip() == text.strip())), None)

    def _comment_lock(self, bead: str, key: str) -> threading.Lock:
        with _LOCKS_GUARD:
            return _LOCKS.setdefault((self.cwd or "", bead, key), threading.Lock())

    def add_label(self, bead: str, label: str, *, if_assignee: str | None = None) -> None:
        self._fence_first(bead, if_assignee, None)
        self._must("label", "add", bead, label)

    def remove_label(self, bead: str, label: str) -> None:
        self._must("label", "remove", bead, label)

    def provenance(self, bead: str, kind: str, source: str, *, ref: str = "", ref_kind: str = "", at: str = "", payload: str = "") -> None:
        """Append an idempotent provenance event. A ref names the event; a ref-less event needs ``at`` (RFC3339)."""
        if not ref and not at:
            msg = "provenance needs a ref or an at"
            raise ValueError(msg)
        a = ["provenance", "record", "--issue", bead, "--kind", kind, "--source", source]
        if ref:
            a += ["--ref", ref, *(["--ref-kind", ref_kind] if ref_kind else [])]
        else:
            a += ["--at", at]
        self._must(*a, *(["--payload", payload] if payload else []))

    def sync(self) -> SyncResult:
        """`bd sync --no-adopt`: pull, merge, push. Its exit codes are positive where `bd dolt push` exits 0 on a rejection,
        and a rejection text under exit 0 still counts as a failure. Never raises for bd's refusal."""
        r = self.call("sync", "--no-adopt")
        text = (r.err or r.out).strip()
        if r.code == 0 and PUSH_REJECTED.search(r.err + r.out):
            return SyncResult(1, text)
        return SyncResult(r.code, text)


def create_argv(new: NewBead) -> list[str]:
    a = ["create", new.title, "--type", new.issue_type]
    for flag, val in (
        ("--id", new.id),
        ("--description", new.description),
        ("--acceptance", new.acceptance_criteria),
        ("--parent", new.parent),
    ):
        if val:
            a += [flag, val]
    if new.priority is not None:
        a += ["--priority", str(new.priority)]
    if new.external_ref:
        a += ["--external-ref", new.external_ref]
    if new.labels:
        a += ["--labels", ",".join(new.labels)]
    if new.deps:
        a += ["--deps", ",".join(new.deps)]
    return a + (["--no-inherit-labels"] if new.no_inherit_labels else [])
