"""An in-memory tracker and the contract every tracker, the fake included, must meet. No pytest import."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from any_tracker.apply import ApplyError, apply
from any_tracker.github import GhError, GitHubTracker
from any_tracker.model import Held, Item, Revision, fingerprint
from any_tracker.plan import Close, plan
from any_tracker.tracker import Tracker, TrackerError, key_held, stale

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from any_tracker.plan import Plan


@dataclass
class _Task:
    id: str
    key: str
    title: str
    body: str
    labels: tuple[str, ...]
    acceptance: str = ""
    closed: bool = False
    holder: str = ""
    comments: int = 0  # written by someone else; the sync's own comments are not counted
    reason: str = ""
    notes: int = 0  # comments the sync wrote


class FakeTracker:
    """A ``Tracker`` over a dict. Like bd it does not keep a key unique by itself; ``create`` checks, as the bd adapter does."""

    def __init__(self) -> None:
        self.tasks: dict[str, _Task] = {}
        self._past: dict[str, list[Revision]] = {}

    def _snapshot(self, t: _Task) -> Held:
        status = "closed" if t.closed else "in_progress" if t.holder else "open"
        touched = bool(t.holder) or t.comments > 0
        return Held(
            t.id,
            t.key,
            fingerprint(t.title, t.body, t.acceptance),
            closed=t.closed,
            touched=touched,
            version=json.dumps([status, t.holder]),
            close_reason=t.reason,
        )

    def _task(self, held: Held) -> _Task:
        t = self.tasks[held.id]
        if self._snapshot(t).version != held.version:
            msg = f"{held.id} changed since it was read"
            raise stale(msg)
        return t

    def _note(self, t: _Task) -> None:
        r = Revision(str(len(self._past[t.id])), t.title, t.body, t.closed, t.acceptance)
        if not self._past[t.id] or self._past[t.id][-1] != replace(r, at=self._past[t.id][-1].at):
            self._past[t.id].append(r)

    def list(self, label: str, /) -> Sequence[Held]:
        return [self._snapshot(t) for t in self.tasks.values() if label in t.labels]

    def create(self, item: Item, /) -> str:
        if holders := sorted(t.id for t in self.tasks.values() if t.key == item.key):
            msg = f"{item.key!r} is held by {', '.join(holders)}"
            raise key_held(msg, tuple(holders))
        task_id = f"fake-{len(self.tasks) + 1}"
        self.tasks[task_id] = _Task(task_id, item.key, item.title, item.body, item.labels, item.acceptance)
        self._past[task_id] = []
        self._note(self.tasks[task_id])
        return task_id

    def update(self, held: Held, item: Item, /) -> Held:
        t = self._task(held)
        t.title, t.body, t.acceptance = item.title, item.body, item.acceptance
        self._note(t)
        return replace(held, fingerprint=item.fingerprint)

    def close(self, held: Held, reason: str, /) -> Held:
        t = self._task(held)  # a claimed task closes too: the sync closes over a holder, fenced on what it read
        t.closed, t.reason = True, reason
        self._note(t)
        return self._snapshot(t)

    def reopen(self, held: Held, /) -> Held:
        t = self._task(held)
        if not t.closed:
            msg = f"{held.id} is not closed"
            raise stale(msg)
        t.closed, t.reason = False, ""
        self._note(t)
        return self._snapshot(t)

    def comment(self, held: Held, _text: str, /) -> None:
        self._task(held).notes += 1  # the sync's own comment leaves the task untouched

    def history(self, held: Held, /) -> Sequence[Revision]:
        return list(self._past[held.id])

    # what a second person does to a task behind the plan's back
    def claim(self, task_id: str, who: str = "someone") -> None:
        self.tasks[task_id].holder = who

    def note(self, task_id: str) -> None:
        self.tasks[task_id].comments += 1


@dataclass(frozen=True)
class Rig:
    """What the contract needs of a tracker under test: the tracker, a label it lists by, and two things another person does."""

    tracker: Tracker
    label: str
    claim: Callable[[str], None]
    note: Callable[[str], None]


def _fail(text: str) -> None:
    raise AssertionError(text)


def _expect(actual: object, expected: object, what: str) -> None:
    if actual != expected:
        _fail(f"{what}: expected {expected!r}, got {actual!r}")


def _check(condition: object, what: str) -> None:
    if not condition:
        _fail(what)


def _refused(kind: str, call: Callable[[], object]) -> None:
    try:
        call()
    except TrackerError as error:
        _expect(error.kind, kind, "the refusal")
    else:
        _fail(f"expected TrackerError({kind!r})")


def tracker_contract(make: Callable[[], Rig]) -> None:
    """Every tracker: create, list, a plan that settles to nothing, rewrite, fenced writes, close, reopen, key held, history."""
    rig = make()
    t, label = rig.tracker, rig.label
    items = [
        Item("k:a", "Alpha", "body a\n\nsecond paragraph", (label,), acceptance="alpha holds"),
        Item("k:b", "Beta", "", (label,), acceptance="beta holds"),
    ]
    first = plan(items, t.list(label))
    _expect([type(s).__name__ for s in first.steps], ["Create", "Create"], "first plan")
    apply(t, first)
    held = t.list(label)
    _expect(sorted(h.key for h in held), ["k:a", "k:b"], "listed keys")
    _check(not plan(items, held), "the plan after applying is not empty (a fixed point)")

    a = next(h for h in held if h.key == "k:a")
    _refused("key_held", lambda: t.create(Item("k:a", "Again", "", (label,), acceptance="again")))
    _expect(len(t.list(label)), 2, "a refused create leaves no second task")

    changed = [Item("k:a", "Alpha 2", "new body", (label,), acceptance="alpha 2 holds"), items[1]]
    again = plan(changed, held)
    _expect([type(s).__name__ for s in again.steps], ["Rewrite"], "plan after an edit")
    rig.claim(a.id)
    _refused("stale", lambda: apply_one(t, again))
    _expect(next(h for h in t.list(label) if h.key == "k:a").fingerprint, a.fingerprint, "a stale write wrote nothing")
    fresh = t.list(label)
    _check(next(h for h in fresh if h.key == "k:a").touched, "a claimed task is not touched")
    apply(t, plan(changed, fresh))
    _check(not plan(changed, t.list(label)), "not settled after the rewrite on a fresh read")

    rig.claim(next(h for h in fresh if h.key == "k:b").id)  # a claimed task must still close: the tracker may refuse a non-assignee
    claimed = t.list(label)
    gone = plan([changed[0]], claimed)
    _expect([type(s).__name__ for s in gone.steps], ["Close"], "a task whose item is gone closes")
    shut = gone.steps[0]
    _check(isinstance(shut, Close) and shut.comment, "a claimed task closes with a comment saying why")
    apply(t, gone)
    closed = t.list(label)
    _expect(sorted(h.key for h in closed if h.closed), ["k:b"], "a claimed task is done and gone")
    _check(not plan([changed[0]], closed), "not settled after the close")

    back = plan([changed[0], items[1]], closed)
    _expect([type(s).__name__ for s in back.steps], ["Reopen"], "a task the sync closed, owed again, is set back to work")
    apply(t, back)
    _check(not next(h for h in t.list(label) if h.key == "k:b").closed, "not reopened")
    _check(not plan([changed[0], items[1]], t.list(label)), "not settled after the reopen")
    _refused("stale", lambda: t.reopen(next(h for h in t.list(label) if h.key == "k:b")))

    rig.note(next(h for h in t.list(label) if h.key == "k:b").id)
    _check(next(h for h in t.list(label) if h.key == "k:b").touched, "a comment does not touch")
    texts = [(r.title, r.body, r.acceptance) for r in t.history(next(h for h in t.list(label) if h.key == "k:a"))]
    _expect(
        texts,
        [("Alpha", "body a\n\nsecond paragraph", "alpha holds"), ("Alpha 2", "new body", "alpha 2 holds")],
        "history keeps each text once",
    )

    reworded = [replace(changed[0], acceptance="alpha 3 holds"), changed[1]]  # only the acceptance changed: that is a rewrite too
    _expect([type(s).__name__ for s in plan(reworded, t.list(label)).steps], ["Rewrite"], "plan after an acceptance-only edit")
    apply(t, plan(reworded, t.list(label)))
    _check(not plan(reworded, t.list(label)), "not settled after an acceptance-only rewrite")


def apply_one(tracker: Tracker, p: Plan) -> None:
    """Apply a plan and let the refusal through as the tracker's own error."""
    try:
        apply(tracker, p)
    except ApplyError as error:
        raise error.cause from error


class FakeGitHub:
    """A ``gh api`` over a dict: one repository's issues and comments, two to a page so a caller that reads one page fails."""

    def __init__(self, repo: str = "o/r") -> None:
        self.repo = repo
        self.issues: dict[int, dict[str, object]] = {}
        self.comments: dict[int, list[dict[str, object]]] = {}
        self.calls: list[tuple[str, str]] = []
        self._clock = 0

    def _tick(self) -> str:
        self._clock += 1
        return f"2026-01-01T00:00:{self._clock:02d}Z"

    def add_issue(self, body: str, title: str = "t", labels: tuple[str, ...] = ()) -> int:
        number = len(self.issues) + 1
        self.issues[number] = {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "assignees": [],
            "comments": 0,
            "labels": [{"name": n} for n in labels],
            "created_at": self._tick(),
        }
        self.comments[number] = []
        return number

    def add_pull(self, body: str) -> int:
        number = self.add_issue(body)
        self.issues[number]["pull_request"] = {}
        return number

    def add_comment(self, number: int, body: str) -> None:
        self.comments[number].append({"body": body, "created_at": self._tick()})
        self.issues[number]["comments"] = len(self.comments[number])

    def assign(self, number: int, login: str = "someone") -> None:
        self.issues[number]["assignees"] = [{"login": login}]

    def __call__(self, args: Sequence[str], input_text: str | None) -> str:
        path, _, query = args[0].partition("?")
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        self.calls.append((method, args[0]))
        prefix = f"repos/{self.repo}/issues"
        if not path.startswith(prefix):
            msg = f"HTTP 404: {path} (not {self.repo})"
            raise GhError(msg)
        parts = path[len(prefix) :].strip("/").split("/") if path != prefix else []
        payload = json.loads(input_text) if input_text else {}

        def pages(rows: Sequence[object]) -> str:
            return "".join(json.dumps(list(rows[i : i + 2])) for i in range(0, len(rows), 2)) or "[]"

        if not parts and method == "GET":
            want = dict(q.split("=", 1) for q in query.split("&") if "=" in q).get("labels")
            return pages([i for i in self.issues.values() if want is None or any(lb["name"] == want for lb in i["labels"])])  # type: ignore[attr-defined]
        if not parts:
            number = self.add_issue(payload["body"], payload["title"], tuple(payload.get("labels", ())))
            return json.dumps(self.issues[number])
        number = int(parts[0])
        if number not in self.issues:
            msg = f"HTTP 404: issue {number}"
            raise GhError(msg)
        if len(parts) == 2:
            if method == "GET":
                return pages(self.comments[number])
            self.add_comment(number, payload["body"])
            return json.dumps(self.comments[number][-1])
        if method == "PATCH":
            self.issues[number].update(payload)
        return json.dumps(self.issues[number])

    def rig(self, label: str) -> Rig:
        return Rig(GitHubTracker(self.repo, self), label, lambda n: self.assign(int(n)), lambda n: self.add_comment(int(n), "a note"))
