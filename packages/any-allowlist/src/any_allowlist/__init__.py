from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from git_porcelain import Repo  # noqa: TC002

__all__ = ["Admission", "Allowed", "Allowlist", "Refused", "Why"]

SUPPORTED_VERSION: Final = 1


class Why(StrEnum):
    NO_LIST = "no_list"
    UNREADABLE = "unreadable"
    UNSUPPORTED_VERSION = "unsupported_version"
    EMPTY_LIST = "empty_list"
    NOT_LISTED = "not_listed"


@dataclass(frozen=True, slots=True)
class Allowed:
    actor: str


@dataclass(frozen=True, slots=True)
class Refused:
    actor: str
    why: Why
    detail: str


type Admission = Allowed | Refused


@dataclass(frozen=True, slots=True)
class Allowlist:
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
