from __future__ import annotations

import re
from typing import Literal

from git_porcelain.errors import GitError

RemoteFailure = Literal["offline", "auth", "rejected", "other"]


class RemoteError(GitError):
    def __init__(self, message: str, *, reason: RemoteFailure, output: str = "") -> None:
        super().__init__(message, retryable=reason == "offline", output=output)
        self.reason: RemoteFailure = reason


_AUTH = re.compile(
    r"authentication failed|permission denied|could not read (username|password)|access denied|"
    r"invalid username or password|repository not found|"
    r"returned error: 40[13]\b|\bHTTP(/[\d.]+)?[ :]+40[13]\b",
    re.IGNORECASE,
)


_REJECTED = re.compile(r"\[rejected\]|non-fast-forward|fetch first|failed to push some refs", re.IGNORECASE)


_OFFLINE = re.compile(
    r"could not resolve host|network is unreachable|connection (timed out|refused)|operation timed out|"
    r"unable to access|could not read from remote repository|does not appear to be a git repository|"
    r"timed out|temporary failure",
    re.IGNORECASE,
)


def classify_remote_failure(stderr: str) -> RemoteFailure:
    if _REJECTED.search(stderr):
        return "rejected"
    if _AUTH.search(stderr):
        return "auth"
    if _OFFLINE.search(stderr):
        return "offline"
    return "other"
