"""any-allowlist: who may queue work, refused by default, read from a branch tip through git.

An allowlist an asker can edit in the same request is not an allowlist. `Allowlist` reads its file from a git ref of the
repository (the default branch's tip), never from a working tree or from the branch under review, and answers `Allowed` or
`Refused` with a closed `Why`. Anything short of a clear yes is a `Refused`: no file, unreadable file, unknown version, empty list.
Every `check` reads the tip again, so a gate at intake and another at start each see the list as it is then.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from git_porcelain import Repo  # noqa: TC002 - the repository port is this package's declared dependency, named in the public field type

__all__ = ["Admission", "Allowed", "Allowlist", "Refused", "Why"]

SUPPORTED_VERSION: Final = 1


class Why(StrEnum):
    """Why an actor was refused. The first four mean the list itself cannot be trusted, so nobody is allowed."""

    NO_LIST = "no_list"  # the ref or the file is not there
    UNREADABLE = "unreadable"  # not UTF-8, not JSON, or not the expected shape
    UNSUPPORTED_VERSION = "unsupported_version"
    EMPTY_LIST = "empty_list"
    NOT_LISTED = "not_listed"  # a good list that does not name this actor


@dataclass(frozen=True, slots=True)
class Allowed:
    actor: str


@dataclass(frozen=True, slots=True)
class Refused:
    actor: str
    why: Why
    detail: str  # for a person to read: where the list was looked for, what was wrong


type Admission = Allowed | Refused


@dataclass(frozen=True, slots=True)
class Allowlist:
    """The file `path` at git ref `ref` of `repo`: `{"version": 1, "users": {"allowed": ["login", ...]}}`.

    `ref` names the default branch's tip, such as ``origin/main`` after a fetch; the caller owns resolving which branch is the
    default and keeping that ref fresh. A git failure (`GitUnavailable`) is raised, never read as a verdict: a caller that
    catches it must refuse. Logins match case-insensitively, as GitHub's do.
    """

    repo: Repo
    ref: str
    path: str

    def check(self, actor: str) -> Admission:
        where = f"{self.path} at {self.ref}"
        tree = self.repo.tree(self.ref)
        data = None if tree is None else tree.read(self.path)
        if data is None:
            return Refused(actor, Why.NO_LIST, f"{where}: not found")
        logins = _logins(data)
        if isinstance(logins, Why):
            return Refused(actor, logins, f"{where}: {logins.value.replace('_', ' ')}")
        if not logins:
            return Refused(actor, Why.EMPTY_LIST, f"{where}: the list is empty")
        if actor.casefold() in logins:
            return Allowed(actor)
        return Refused(actor, Why.NOT_LISTED, f"{where}: {actor!r} is not listed")


def _logins(data: bytes) -> frozenset[str] | Why:
    try:
        doc: object = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return Why.UNREADABLE
    if not isinstance(doc, dict):
        return Why.UNREADABLE
    if doc.get("version") != SUPPORTED_VERSION:
        return Why.UNSUPPORTED_VERSION
    users = doc.get("users")
    allowed = users.get("allowed") if isinstance(users, dict) else None
    if not isinstance(allowed, list) or not all(isinstance(login, str) and login for login in allowed):
        return Why.UNREADABLE
    return frozenset(login.casefold() for login in allowed)
