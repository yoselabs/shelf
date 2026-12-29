from __future__ import annotations

from typing import TYPE_CHECKING, NotRequired, TypedDict

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from git_porcelain.identity import Identity


class SendOptions(TypedDict):
    timeout: float
    config: NotRequired[Mapping[str, str] | None]


class PushOptions(TypedDict):
    ambient: Mapping[str, str]
    timeout: NotRequired[float]
    config: NotRequired[Mapping[str, str] | None]


class CommitOptions(TypedDict):
    author: Identity
    committer: Identity
    ambient: Mapping[str, str]
    config: NotRequired[Mapping[str, str] | None]


class EmptyCommitOptions(CommitOptions):
    timeout: NotRequired[float]


class MergeCommitOptions(CommitOptions):
    message: str
    trailers: NotRequired[Iterable[tuple[str, str]]]
