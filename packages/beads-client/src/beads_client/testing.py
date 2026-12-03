"""Owning semantic read fake and shared contract; Script separately controls transport replies. No pytest import."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from typing import TYPE_CHECKING

from beads_client.errors import BdError, ErrorKind
from beads_client.records import Bead, Dep
from beads_client.runner import BdRun

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from beads_client.reads import ReadyReadClient, TaskReadClient


class Script:
    """A Runner that answers from a queue (an empty queue answers exit 0, no output) and records every argv."""

    def __init__(self) -> None:
        self.replies: list[BdRun] = []
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], _cwd: str | None) -> BdRun:
        self.calls.append(argv)
        return self.replies.pop(0) if self.replies else BdRun(0, "", "")

    def say(self, out: str = "", err: str = "", code: int = 0) -> Script:
        self.replies.append(BdRun(code, out, err))
        return self


class FakeBdRunner:
    """A stateful stand-in for bd's ``create`` (with ``--id``), ``show``, ``list`` and ``update`` over an in-memory backlog.

    A Runner: pass it to ``Bd(run=...)``. ``beads`` holds bd's own JSON rows by id; ``calls`` records every argv.
    Verbs and flags it does not know answer exit 1, so a test cannot pass on a call the real bd would refuse.
    """

    def __init__(self) -> None:
        self.beads: dict[str, dict[str, object]] = {}
        self.calls: list[list[str]] = []

    def seed(self, bead_id: str, *, title: str = "", description: str = "", status: str = "open") -> None:
        self.beads[bead_id] = {"id": bead_id, "title": title, "description": description, "status": status}

    def __call__(self, argv: list[str], _cwd: str | None) -> BdRun:
        self.calls.append(argv)
        verb, *rest = argv[3:-1]
        handler = {"create": self._create, "show": self._show, "list": self._list, "update": self._update}.get(verb)
        return handler(rest) if handler else BdRun(1, "", f"unknown command {verb!r}")

    @staticmethod
    def _flags(args: list[str]) -> tuple[list[str], dict[str, list[str]]]:
        positional: list[str] = []
        flags: dict[str, list[str]] = {}
        i = 0
        while i < len(args):
            if args[i].startswith("-"):
                name = args[i]
                if name == "--all":
                    flags.setdefault(name, []).append("")
                    i += 1
                else:
                    flags.setdefault(name, []).append(args[i + 1])
                    i += 2
            else:
                positional.append(args[i])
                i += 1
        return positional, flags

    def _missing(self, bead_id: str) -> BdRun:
        return BdRun(1, "", f"Issue {bead_id} not found")

    def _create(self, args: list[str]) -> BdRun:
        (title,), flags = self._flags(args)
        bead_id = flags["--id"][0] if "--id" in flags else f"fake-{len(self.beads) + 1}"
        if bead_id in self.beads:
            return BdRun(1, "", f"issue {bead_id} already exists")
        row: dict[str, object] = {"id": bead_id, "title": title, "status": "open", "issue_type": flags.get("--type", ["task"])[0]}
        row["description"] = flags.get("--description", [""])[0]
        self.beads[bead_id] = row
        return BdRun(0, json.dumps(row), "")

    def _show(self, args: list[str]) -> BdRun:
        row = self.beads.get(args[0])
        return BdRun(0, json.dumps([row]), "") if row else self._missing(args[0])

    def _list(self, args: list[str]) -> BdRun:
        _, flags = self._flags(args)
        rows = [r for r in self.beads.values() if "--all" in flags or r["status"] != "closed"]
        return BdRun(0, json.dumps(rows), "")

    def _update(self, args: list[str]) -> BdRun:
        (bead_id,), flags = self._flags(args)
        row = self.beads.get(bead_id)
        if row is None:
            return self._missing(bead_id)
        for flag, key in (("--title", "title"), ("--description", "description"), ("--status", "status")):
            if flag in flags:
                row[key] = flags[flag][0]
        for pair in flags.get("--set-metadata", []):
            name, _, value = pair.partition("=")
            meta = row.setdefault("metadata", {})
            if isinstance(meta, dict):
                meta[name] = value
        return BdRun(0, json.dumps([row]), "")


class FakeTaskReadClient:
    """A separate in-memory backlog seeded with records and persistent typed read faults.

    Unknown IDs and explicit not_found faults return None. Other faults take precedence
    over seeded records and raise BdError with their supplied diagnostic fields.
    `ready` names the seeded records the tracker reports ready, in its order: the fake seeds
    readiness and never computes it. Per-id faults apply to show only; `ready_fault` fails every ready read.
    """

    def __init__(
        self,
        records: Iterable[Bead] = (),
        *,
        faults: Mapping[str, BdError] | None = None,
        ready: Iterable[str] = (),
        ready_fault: BdError | None = None,
    ) -> None:
        self._records = {record.id: deepcopy(record) for record in records}
        self._faults = dict(faults or {})
        self._ready = tuple(ready)
        if unknown := [task_id for task_id in self._ready if task_id not in self._records]:
            msg = f"ready ids must be seeded records: {unknown}"
            raise ValueError(msg)
        if len(set(self._ready)) != len(self._ready):
            msg = f"ready ids must be unique: {list(self._ready)}"
            raise ValueError(msg)
        self._ready_fault = ready_fault
        self.reads: list[str] = []
        self.ready_reads: list[str] = []

    def show(self, task_id: str) -> Bead | None:
        self.reads.append(task_id)
        if fault := self._faults.get(task_id):
            if fault.kind == "not_found":
                return None
            raise BdError(fault.kind, fault.text, fault.missing_sections)
        return deepcopy(self._records.get(task_id))

    def ready(self, label: str = "") -> list[Bead]:
        """Snapshots of the seeded ready records carrying `label` (all when empty), in seeded order."""
        self.ready_reads.append(label)
        if fault := self._ready_fault:
            raise BdError(fault.kind, fault.text, fault.missing_sections)
        rows = (self._records[task_id] for task_id in self._ready)
        return [deepcopy(record) for record in rows if not label or label in record.labels]


def _expect(actual: object, expected: object) -> None:
    if actual != expected:
        msg = f"expected {expected!r}, got {actual!r}"
        raise AssertionError(msg)


def task_read_contract(make: Callable[[tuple[Bead, ...], Mapping[str, BdError]], TaskReadClient]) -> None:
    """Assert success, authoritative absence, separate backlog instances and typed read failures."""
    record = Bead(
        "read-1",
        title="One task",
        description="  Raw requirements\n\nKeep *meaning*.\n",
        acceptance_criteria="Acceptance\n  stays raw.\n",
        parent="read-parent",
        dependencies=(Dep("read-0", "blocks", "Earlier", "closed"), Dep("read-parent", "parent-child")),
    )
    client = make((record, Bead("read-empty")), {})
    _expect(client.show(record.id), record)
    _expect(client.show("read-empty"), Bead("read-empty"))
    _expect(client.show("read-absent"), None)
    _expect(client.show(record.id), record)
    other = replace(record, description="A different configured backlog")
    _expect(make((other,), {}).show(record.id), other)
    _expect(client.show(record.id), record)
    _expect(make((record,), {record.id: BdError("not_found", f"Issue {record.id} not found")}).show(record.id), None)
    kinds: tuple[ErrorKind, ...] = ("malformed", "missing_binary", "timeout", "other")
    for kind in kinds:
        fault = BdError(kind, f"read failed: {kind}")
        failed = make((record,), {record.id: fault})
        try:
            failed.show(record.id)
        except BdError as error:
            _expect(error.kind, kind)
            if not error.text:
                msg = f"{kind} lost its diagnostic text"
                raise AssertionError(msg) from error
        else:
            msg = f"{kind} became a successful or absent read"
            raise AssertionError(msg)


def _expect_failure(read: Callable[[], object], kind: ErrorKind) -> None:
    try:
        read()
    except BdError as error:
        _expect(error.kind, kind)
        if not error.text:
            msg = f"{kind} lost its diagnostic text"
            raise AssertionError(msg) from error
    else:
        msg = f"{kind} became a successful read"
        raise AssertionError(msg)


def ready_read_contract(
    make: Callable[[tuple[Bead, ...], tuple[str, ...], BdError | None], ReadyReadClient],
) -> None:
    """Assert order, label filtering, empty results, decoded scheduling fields and typed failures."""
    first = Bead("r-3", title="Third id, first in line", status="open", issue_type="task", priority=2, labels=("auto",))
    second = Bead("r-1", issue_type="bug", priority=0, assignee="worker-1", labels=("auto", "shelf"), parent="r-epic")
    third = Bead("r-2", issue_type="feature", priority=1, labels=("manual",))
    waiting = Bead("r-0", status="open", issue_type="task", priority=0, labels=("auto",))
    plain = Bead("r-plain")
    records = (waiting, third, first, second, plain)
    client = make(records, (first.id, second.id, third.id), None)
    _expect(client.ready(), [first, second, third])
    _expect(client.ready("auto"), [first, second])
    _expect(client.ready("absent-label"), [])
    _expect([record.priority for record in make(records, (plain.id,), None).ready()], [None])
    _expect(make(records, (), None).ready(), [])
    _expect(make((third, plain), (plain.id, third.id), None).ready(), [plain, third])
    _expect(client.ready(), [first, second, third])
    kinds: tuple[ErrorKind, ...] = ("malformed", "missing_binary", "timeout", "other")
    for kind in kinds:
        _expect_failure(make(records, (first.id,), BdError(kind, f"ready failed: {kind}")).ready, kind)
