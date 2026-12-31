from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING

from any_tracker.github import GhError, GitHubTracker
from any_tracker.testing import Rig

if TYPE_CHECKING:
    from collections.abc import Sequence


PAGE = 2
COMMENT_PATH = 2


def _labelled(issue: dict[str, object], name: str) -> bool:
    labels = issue["labels"]
    raw: list[object] = list(labels) if isinstance(labels, list) else []
    return any(isinstance(lb, Mapping) and lb["name"] == name for lb in raw)


class FakeGitHub:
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
            return "".join(json.dumps(list(rows[i : i + PAGE])) for i in range(0, len(rows), PAGE)) or "[]"

        if not parts and method == "GET":
            want = dict(q.split("=", 1) for q in query.split("&") if "=" in q).get("labels")
            return pages([i for i in self.issues.values() if want is None or _labelled(i, want)])
        if not parts:
            number = self.add_issue(payload["body"], payload["title"], tuple(payload.get("labels", ())))
            return json.dumps(self.issues[number])
        number = int(parts[0])
        if number not in self.issues:
            msg = f"HTTP 404: issue {number}"
            raise GhError(msg)
        if len(parts) == COMMENT_PATH:
            if method == "GET":
                return pages(self.comments[number])
            self.add_comment(number, payload["body"])
            return json.dumps(self.comments[number][-1])
        if method == "PATCH":
            self.issues[number].update(payload)
        return json.dumps(self.issues[number])

    def rig(self, label: str) -> Rig:
        return Rig(GitHubTracker(self.repo, self), label, lambda n: self.assign(int(n)), lambda n: self.add_comment(int(n), "a note"))
