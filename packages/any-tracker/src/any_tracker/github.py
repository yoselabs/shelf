"""The GitHub Issues adapter: ``Tracker`` over ``gh api``. Needs the ``gh`` CLI, signed in; no Python dependency.

Every call names its repository in the endpoint (``repos/<owner>/<name>/...``), never the current directory's git remote, so a
caller sitting in one repository cannot write to it by accident.

How a task sits in an issue: the first line of the body is ``<!-- any-tracker:key=<key> -->`` (the external ref, found again by a scan,
never a cache); the caller's body follows; the acceptance follows ``<!-- any-tracker:acceptance -->``. GitHub keeps no history of an
issue's text through REST, so each text written adds a hidden revision comment, which ``history`` reads back.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import cast
from urllib.parse import quote

from any_tracker.model import Held, Item, Revision, fingerprint
from any_tracker.tracker import TrackerError, failed, key_held, stale

KEY = "any-tracker:key="
ACCEPTANCE = "<!-- any-tracker:acceptance -->"
REVISION = "any-tracker:rev "
CLOSED = "closed: "
MARK = "[any-tracker]"  # last line of every comment this adapter writes

Gh = Callable[[Sequence[str], str | None], str]
"""Runs ``gh api <args>`` with the given stdin and returns stdout; raises ``GhError`` when gh fails."""


class GhError(TrackerError):
    """A ``gh api`` call did not succeed; the text is gh's own."""


def gh_cli(args: Sequence[str], input_text: str | None) -> str:
    try:
        done = subprocess.run(["gh", "api", *args], input=input_text, capture_output=True, text=True, check=False, timeout=60)
    except subprocess.TimeoutExpired as error:
        msg = f"gh api {args[0]}: no answer in 60 s"
        raise GhError(msg) from error
    if done.returncode != 0:
        msg = f"gh api {' '.join(args)}: {(done.stderr or done.stdout).strip()}"
        raise GhError(msg)
    return done.stdout


type Raw = dict[str, object]


@dataclass(frozen=True)
class _Issue:
    number: str
    title: str
    body: str
    state: str
    assignees: tuple[str, ...]
    comments: int
    created_at: str
    labels: tuple[str, ...]
    is_pull: bool


@dataclass(frozen=True)
class _Comment:
    body: str
    created_at: str

    @property
    def ours(self) -> bool:
        return self.body.rstrip().endswith(MARK)


def _issue(raw: Raw) -> _Issue:
    people = cast("list[Raw]", raw.get("assignees") or [])
    return _Issue(
        str(raw["number"]),
        str(raw.get("title") or ""),
        str(raw.get("body") or ""),
        str(raw["state"]),
        tuple(sorted(str(p["login"]) for p in people)),
        int(str(raw.get("comments") or 0)),
        str(raw.get("created_at") or ""),
        tuple(str(lb["name"]) for lb in cast("list[Raw]", raw.get("labels") or [])),
        "pull_request" in raw,
    )


def _all_pages(text: str) -> list[Raw]:
    """``gh api --paginate`` prints one JSON array per page back to back; one ``loads`` of the whole fails past a page."""
    decoder, found, at = json.JSONDecoder(), cast("list[Raw]", []), 0
    text = text.strip()
    while at < len(text):
        page, at = decoder.raw_decode(text, at)
        found += cast("list[Raw]", page)
        while at < len(text) and text[at].isspace():
            at += 1
    return found


def _join_body(item: Item) -> str:
    return f"<!-- {KEY}{item.key} -->\n\n{item.body}\n\n{ACCEPTANCE}\n{item.acceptance}"


def _marker_key(body: str) -> str | None:
    first = body.lstrip().split("\n", 1)[0].strip()
    if first.startswith(f"<!-- {KEY}") and first.endswith("-->"):
        return first[len(f"<!-- {KEY}") : -len("-->")].strip()
    return None


def _split_body(body: str) -> tuple[str, str]:
    """The caller's body and acceptance; a body edited by hand reads as whatever text it now holds, so the plan rewrites it."""
    rest = body.lstrip().split("\n", 1)[1] if "\n" in body.lstrip() else ""
    text, _, acceptance = rest.rpartition(ACCEPTANCE)
    return (text if _ else rest).strip(), acceptance.strip()


def _issue_state(issue: _Issue) -> str:
    return json.dumps([issue.state, list(issue.assignees)])


class GitHubTracker:
    """Tasks are issues of one repository, found by their key marker, listed by label (state ``all``, pull requests left out).

    GitHub offers no compare-and-set on an issue, so a fence is a fresh read, a compare of (state, assignees) with what was planned
    from, then the write: a change landing between the read and the write is not caught (a window of one API round trip). A create
    looks the key up before and after, as the bd adapter does; of two racing creates the earlier by (created_at, number) keeps the key.
    """

    def __init__(self, repo: str, gh: Gh = gh_cli) -> None:
        if repo.count("/") != 1 or not all(repo.split("/")):
            msg = f"repo must be 'owner/name', got {repo!r}"
            raise ValueError(msg)
        self._repo, self._gh = repo, gh
        self._written: set[str] = set()  # issues this instance wrote: GitHub's list lags a write by seconds, a read by number does not

    def list(self, label: str, /) -> Sequence[Held]:
        return [self._task_of(i) for i in self._scan_issues(label) if _marker_key(i.body) is not None]

    def create(self, item: Item, /) -> str:
        if "-->" in item.key or "\n" in item.key:
            msg = f"a key cannot hold '-->' or a newline: {item.key!r}"
            raise failed(msg)
        if holders := self._holding(item.key):
            ids = tuple(h.number for h in holders)
            msg = f"{item.key!r} is held by {', '.join(ids)}"
            raise key_held(msg, ids)
        made = _issue(self._call(self._path("issues"), {"title": item.title, "body": _join_body(item), "labels": [*item.labels]}))
        self._written.add(made.number)
        self._write_revision(made.number, item)
        seen = self._holding(item.key)  # a listing can lag a write: ours is counted even when it is not there yet
        first = min([made, *(h for h in seen if h.number != made.number)], key=lambda i: (i.created_at, int(i.number)))
        if first.number != made.number:  # the earliest keeps the key; each racer decides the same way, so one is left
            self._call(self._path("issues", made.number), {"state": "closed"}, "PATCH")
            msg = f"{item.key!r} was taken at the same time by {first.number}"
            raise key_held(msg, (first.number,))
        return made.number

    def update(self, held: Held, item: Item, /) -> Held:
        self._check_unchanged(held)
        if held.fingerprint != item.fingerprint:
            self._call(self._path("issues", held.id), {"title": item.title, "body": _join_body(item)}, "PATCH")
            self._write_revision(held.id, item)
        return replace(held, fingerprint=item.fingerprint)

    def close(self, held: Held, reason: str, /) -> Held:
        self._check_unchanged(held)
        self._write_comment(held.id, f"{CLOSED}{reason}")
        issue = _issue(self._call(self._path("issues", held.id), {"state": "closed"}, "PATCH"))
        return replace(held, closed=True, version=_issue_state(issue), close_reason=reason)

    def reopen(self, held: Held, /) -> Held:
        self._check_unchanged(held)
        if not held.closed:
            msg = f"{held.id} is not closed"
            raise stale(msg)
        issue = _issue(self._call(self._path("issues", held.id), {"state": "open"}, "PATCH"))
        return replace(held, closed=False, version=_issue_state(issue), close_reason="")

    def comment(self, held: Held, text: str, /) -> None:
        self._write_comment(held.id, text)

    def history(self, held: Held, /) -> Sequence[Revision]:
        opening = f"<!-- {REVISION}"
        found: list[Revision] = []
        for c in self._scan_comments(held.id):
            if c.ours and c.body.strip().startswith(opening):
                data = cast("Raw", json.loads(c.body.strip()[len(opening) : c.body.index(" -->")]))
                found.append(Revision(c.created_at, str(data["title"]), str(data["body"]), bool(data["closed"]), str(data["acceptance"])))
        return found

    # -- plumbing -----------------------------------------------------------------------------

    def _path(self, *parts: str) -> str:
        return "/".join(["repos", self._repo, *parts])

    def _call(self, path: str, payload: Raw | None = None, method: str | None = None) -> Raw:
        args = [path] if payload is None else [path, "-X", method or "POST", "--input", "-"]
        try:
            out = self._gh(args, None if payload is None else json.dumps(payload))
            return cast("Raw", json.loads(out)) if out.strip() else {}
        except (GhError, ValueError) as error:
            msg = f"{self._repo}: {error}"
            raise TrackerError(msg) from error

    def _list(self, path: str) -> Sequence[Raw]:
        try:
            return _all_pages(self._gh([path, "--paginate"], None))
        except (GhError, ValueError) as error:
            msg = f"{self._repo}: {error}"
            raise TrackerError(msg) from error

    def _scan_issues(self, label: str | None = None) -> Sequence[_Issue]:
        query = "state=all&per_page=100" + (f"&labels={quote(label)}" if label else "")
        listed = {i.number: i for i in map(_issue, self._list(f"{self._path('issues')}?{query}")) if not i.is_pull}
        for number in self._written:  # our own writes are read by number, over whatever the lagging list says of them
            listed[number] = _issue(self._call(self._path("issues", number)))
        return [i for i in listed.values() if label is None or label in i.labels]

    def _scan_comments(self, number: str) -> Sequence[_Comment]:
        rows = self._list(f"{self._path('issues', number, 'comments')}?per_page=100")
        return [_Comment(str(r.get("body") or ""), str(r.get("created_at") or "")) for r in rows]

    def _holding(self, key: str) -> Sequence[_Issue]:
        """Every issue holding the key, the earliest first. A fresh scan every time: a cache would hide the racing create."""
        found = [i for i in self._scan_issues() if _marker_key(i.body) == key]
        return sorted(found, key=lambda i: (i.created_at, int(i.number)))

    def _task_of(self, issue: _Issue) -> Held:
        comments = self._scan_comments(issue.number) if issue.comments else []
        reasons = [c.body[len(CLOSED) :].rsplit("\n\n", 1)[0] for c in comments if c.ours and c.body.startswith(CLOSED)]
        body, acceptance = _split_body(issue.body)
        closed = issue.state == "closed"
        return Held(
            issue.number,
            _marker_key(issue.body) or "",
            fingerprint(issue.title, body, acceptance),
            closed=closed,
            touched=bool(issue.assignees) or any(not c.ours for c in comments),
            version=_issue_state(issue),
            close_reason=reasons[-1] if closed and reasons else "",
        )

    def _check_unchanged(self, held: Held) -> None:
        self._written.add(held.id)
        if _issue_state(_issue(self._call(self._path("issues", held.id)))) != held.version:
            msg = f"{held.id} changed since it was read"
            raise stale(msg)

    def _write_comment(self, number: str, text: str) -> None:
        self._written.add(number)
        self._call(self._path("issues", number, "comments"), {"body": f"{text}\n\n{MARK}"})

    def _write_revision(self, number: str, item: Item) -> None:
        data = json.dumps({"title": item.title, "body": item.body, "acceptance": item.acceptance, "closed": False})
        safe = data.replace(">", "\\u003e")  # a revision must not close its own HTML comment
        self._call(self._path("issues", number, "comments"), {"body": f"<!-- {REVISION}{safe} -->\n\n{MARK}"})
