from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, NotRequired, TypedDict

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Sequence
    from pathlib import Path


class ConsumerResult(TypedDict):
    steps: list[dict[str, object]]
    flags: list[str]
    commit: NotRequired[str]
    causes: NotRequired[list[dict[str, str]]]
    upgrade_reused: NotRequired[bool]
    upgrade_ready: NotRequired[bool]
    check_source: NotRequired[Literal["apply-clean-clone"]]


class Record(TypedDict):
    sha: str
    ref: str
    version: str
    tag: str
    green: bool
    consumers: dict[str, ConsumerResult]
    at: str
    reused_from: NotRequired[str]


@dataclass(frozen=True)
class Consumer:
    name: str
    project: str


@dataclass(frozen=True)
class Candidate:
    path: Path
    sha: str
    version: str
    tag: str


@dataclass(frozen=True)
class Commands:
    engine: Callable[[Candidate], tuple[str, ...]]
    check: tuple[str, ...]
    logs: Path | None = None
    stop: threading.Event | None = None
    steps: tuple[str, ...] = ("just",)
    mode: str = "trial"
    fresh: bool = False
    config: Path | None = None


@dataclass(frozen=True)
class Kept:
    log: Path | None
    stop: threading.Event | None


@dataclass(frozen=True)
class Trial:
    consumer: Consumer
    candidate: Candidate
    commands: Commands
    execute: Callable[[str, Sequence[str], Path, dict[str, str], Kept], tuple[dict[str, object], str]]
    limit: float

    def run(self, name: str, argv: Sequence[str], tree: Path, env: dict[str, str]) -> tuple[dict[str, object], str]:
        log = self.commands.logs
        path = log / f"{self.candidate.sha}-{self.consumer.name}-{name}.log" if log else None
        return self.execute(name, argv, tree, {**env, "GATE_TEST_PRIORITY": "1"}, Kept(path, self.commands.stop))
