from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, ClassVar

from beads_client.errors import BdError, ErrorKind
from beads_client.records import Bead, Dep
from beads_client.runner import BdRun

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from beads_client.reads import ReadyReadClient, TaskReadClient


class Script:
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
    _BOOLEAN = frozenset({"--all", "--claim", "--force", "--no-inherit-labels"})
    _KNOWN: ClassVar[dict[str, frozenset[str]]] = {
        "create": frozenset(
            {
                "--type",
                "--id",
                "--description",
                "--acceptance",
                "--parent",
                "--priority",
                "--labels",
                "--deps",
                "--external-ref",
                "--no-inherit-labels",
            }
        ),
        "show": frozenset(),
        "list": frozenset({"-n", "--all", "--status", "--label", "--external-ref", "--parent"}),
        "dep": frozenset({"--type"}),
        "update": frozenset(
            {
                "--title",
                "--description",
                "--acceptance",
                "--status",
                "--assignee",
                "--notes",
                "--claim",
                "--set-metadata",
                "--unset-metadata",
                "--if-status",
                "--if-assignee",
            }
        ),
        "close": frozenset({"--reason", "--force"}),
        "comments": frozenset(),
        "history": frozenset(),
        "where": frozenset(),
    }

    def __init__(self) -> None:
        self.beads: dict[str, dict[str, object]] = {}
        self.calls: list[list[str]] = []
        self._comments: dict[str, list[dict[str, str]]] = {}
        self._history: dict[str, list[dict[str, object]]] = {}
        self.edges: dict[str, list[tuple[str, str]]] = {}

    def seed(self, bead_id: str, *, title: str = "", description: str = "", status: str = "open") -> None:
        self.beads[bead_id] = {"id": bead_id, "title": title, "description": description, "status": status}

    def __call__(self, argv: list[str], _cwd: str | None) -> BdRun:
        self.calls.append(argv)
        actor, (verb, *rest) = argv[2], argv[3:-1]
        handlers = {
            "create": self._create,
            "show": self._show,
            "list": self._list,
            "update": partial(self._update, actor=actor),
            "close": partial(self._close, actor=actor),
            "comments": partial(self._comments_verb, actor=actor),
            "history": self._history_of,
            "where": self._where,
            "dep": self._dep_verb,
        }
        handler = handlers.get(verb)
        if handler is None:
            return BdRun(1, "", f"unknown command {verb!r}")
        _, flags = self._flags(rest)
        if unknown := sorted(set(flags) - self._KNOWN[verb]):
            return BdRun(1, "", f"unknown flag: {unknown[0]}")
        return handler(rest)

    @staticmethod
    def _where(_rest: list[str]) -> BdRun:
        return BdRun(0, json.dumps({"path": "/fake/.beads/embeddeddolt", "schema_version": 1}), "")

    @classmethod
    def _flags(cls, args: list[str]) -> tuple[list[str], dict[str, list[str]]]:
        positional: list[str] = []
        flags: dict[str, list[str]] = {}
        i = 0
        while i < len(args):
            if args[i].startswith("-"):
                name = args[i]
                if name in cls._BOOLEAN:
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

    @staticmethod
    def _labels(row: dict[str, object]) -> list[object]:
        labels = row.get("labels")
        return labels if isinstance(labels, list) else []

    def _row(self, bead_id: str) -> dict[str, object]:
        row = dict(self.beads[bead_id])
        row["comment_count"] = len(self._comments.get(bead_id, []))
        deps = self.edges.get(bead_id, [])
        if deps:
            row["dependencies"] = [
                {"id": other, "dependency_type": kind, "status": self.beads[other]["status"], "title": self.beads[other].get("title", "")}
                for other, kind in deps
                if other in self.beads
            ]
        return row

    def _dep_verb(self, args: list[str]) -> BdRun:
        positional, flags = self._flags(args)
        verb, bead_id, other = positional
        if bead_id not in self.beads or other not in self.beads:
            return self._missing(bead_id if bead_id not in self.beads else other)
        edges = self.edges.setdefault(bead_id, [])
        kind = flags.get("--type", ["blocks"])[0]
        if verb == "remove":
            self.edges[bead_id] = [e for e in edges if e[0] != other]
            return BdRun(0, json.dumps({"status": "removed"}), "")
        if self._reaches(other, bead_id):
            return BdRun(1, "", f"adding {bead_id} -> {other} would create a cycle")
        if (other, kind) not in edges:
            edges.append((other, kind))
        return BdRun(0, json.dumps({"status": "added"}), "")

    def _reaches(self, start: str, target: str) -> bool:
        stack, seen = [start], set()
        while stack:
            node = stack.pop()
            if node == target:
                return True
            if node not in seen:
                seen.add(node)
                stack.extend(o for o, k in self.edges.get(node, []) if k == "blocks")
        return False

    def _record(self, bead_id: str) -> None:
        row = self.beads[bead_id]
        issue = {k: row.get(k, "") for k in ("id", "title", "description", "status", "acceptance_criteria")}
        self._history.setdefault(bead_id, []).append(
            {
                "CommitHash": f"c{sum(map(len, self._history.values()))}",
                "CommitDate": f"t{sum(map(len, self._history.values())):06d}",
                "Issue": issue,
            }
        )

    def _create(self, args: list[str]) -> BdRun:
        (title,), flags = self._flags(args)
        bead_id = flags["--id"][0] if "--id" in flags else f"fake-{len(self.beads) + 1}"
        if bead_id in self.beads:
            return BdRun(1, "", f"issue {bead_id} already exists")
        row: dict[str, object] = {"id": bead_id, "title": title, "status": "open", "issue_type": flags.get("--type", ["task"])[0]}
        row["description"] = flags.get("--description", [""])[0]
        row["acceptance_criteria"] = flags.get("--acceptance", [""])[0]
        row["created_at"] = f"t{len(self.beads) + 1:06d}"
        if "--external-ref" in flags:
            row["external_ref"] = flags["--external-ref"][0]
        if "--labels" in flags:
            row["labels"] = flags["--labels"][0].split(",")
        edges = [(d, "blocks") for d in flags.get("--deps", [""])[0].split(",") if d]
        if "--parent" in flags:
            row["parent"] = flags["--parent"][0]
            edges.append((flags["--parent"][0], "parent-child"))
        missing = [o for o, _ in edges if o not in self.beads]
        if missing:
            return self._missing(missing[0])
        self.edges[bead_id] = edges
        self.beads[bead_id] = row
        self._record(bead_id)
        return BdRun(0, json.dumps(row), "")

    def _show(self, args: list[str]) -> BdRun:
        missing = [i for i in args if i not in self.beads]
        return BdRun(0, json.dumps([self._row(i) for i in args]), "") if not missing else self._missing(missing[0])

    def _list(self, args: list[str]) -> BdRun:
        _, flags = self._flags(args)
        wanted_labels = flags.get("--label", [])
        statuses: list[str] = flags["--status"][0].split(",") if "--status" in flags else []
        rows = [
            self._row(bead_id)
            for bead_id, r in self.beads.items()
            if ("--all" in flags or r["status"] != "closed")
            and (not statuses or r["status"] in statuses)
            and all(label in self._labels(r) for label in wanted_labels)
            and ("--external-ref" not in flags or r.get("external_ref") == flags["--external-ref"][0])
            and ("--parent" not in flags or r.get("parent") == flags["--parent"][0])
        ]
        return BdRun(0, json.dumps(rows) if rows else "", "")

    def _update(self, args: list[str], *, actor: str) -> BdRun:
        (bead_id,), flags = self._flags(args)
        row = self.beads.get(bead_id)
        if row is None:
            return self._missing(bead_id)
        stale = self._stale(bead_id, row, flags)
        if stale:
            return BdRun(
                13,
                json.dumps({"error": f"1 of 1 issues failed to update: {stale}", "guard_mismatch": True}),
                f"Error updating {bead_id}: {stale}",
            )
        if "--claim" in flags:
            holder = row.get("assignee", "")
            if holder and holder != actor:
                return BdRun(1, "", f"Error updating {bead_id}: issue already claimed by {holder}")
            row["assignee"], row["status"] = actor, "in_progress"
        for flag, key in (
            ("--title", "title"),
            ("--description", "description"),
            ("--acceptance", "acceptance_criteria"),
            ("--status", "status"),
            ("--assignee", "assignee"),
        ):
            if flag in flags:
                row[key] = flags[flag][0]
        if flags.get("--status") == ["open"]:
            row.pop("closed_at", None)
            row.pop("close_reason", None)
        self._metadata(row, flags)
        self._record(bead_id)
        return BdRun(0, json.dumps([self._row(bead_id)]), "")

    @staticmethod
    def _metadata(row: dict[str, object], flags: dict[str, list[str]]) -> None:
        meta = row.setdefault("metadata", {}) if "--set-metadata" in flags else row.get("metadata")
        if not isinstance(meta, dict):
            return
        for name in flags.get("--unset-metadata", []):
            meta.pop(name, None)
        for pair in flags.get("--set-metadata", []):
            name, _, value = pair.partition("=")
            meta[name] = value

    @staticmethod
    def _stale(bead_id: str, row: dict[str, object], flags: dict[str, list[str]]) -> str:
        if "--if-status" in flags and row.get("status") != flags["--if-status"][0]:
            return f'status mismatch: {bead_id} has status "{row.get("status")}", expected "{flags["--if-status"][0]}"'
        if "--if-assignee" in flags and row.get("assignee", "") != flags["--if-assignee"][0]:
            return f'assignee mismatch: {bead_id} is held by "{row.get("assignee", "")}", expected "{flags["--if-assignee"][0]}"'
        return ""

    def _close(self, args: list[str], *, actor: str) -> BdRun:
        (bead_id,), flags = self._flags(args)
        row = self.beads.get(bead_id)
        if row is None:
            return self._missing(bead_id)
        holder = row.get("assignee", "")
        if holder and holder != actor and "--force" not in flags:
            msg = f'cannot close {bead_id}: assignee is "{holder}", actor is "{actor}"; reclaim or use --force to override'
            return BdRun(1, "", msg)
        row["status"], row["close_reason"] = "closed", flags.get("--reason", [""])[0]
        self._record(bead_id)
        return BdRun(0, json.dumps([self._row(bead_id)]), "")

    def _comments_verb(self, args: list[str], *, actor: str) -> BdRun:
        positional, _ = self._flags(args)
        if positional[0] == "add":
            _, bead_id, text = positional
            if bead_id not in self.beads:
                return self._missing(bead_id)
            self._comments.setdefault(bead_id, []).append({"author": actor, "text": text, "created_at": ""})
            self._record(bead_id)
            return BdRun(0, json.dumps(self._comments[bead_id][-1]), "")
        if positional[0] not in self.beads:
            return self._missing(positional[0])
        return BdRun(0, json.dumps(self._comments.get(positional[0], [])), "")

    def _history_of(self, args: list[str]) -> BdRun:
        (bead_id,), _ = self._flags(args)
        if bead_id not in self.beads:
            return self._missing(bead_id)
        return BdRun(0, json.dumps(list(reversed(self._history.get(bead_id, [])))), "")


class FakeTaskReadClient:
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
