from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, Self

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from gate_runner.runner import RunResult


def pytest_unfiltered(env: Mapping[str, str]) -> bool:
    display = {"-q", "-qq", "--quiet", "-v", "-vv", "--verbose", "-s", "--disable-warnings", "--no-header", "--no-summary"}
    return all(word in display for word in env.get("PYTEST_ADDOPTS", "").split())


def json_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    entries: dict[object, object] = value
    return {name: item for name, item in entries.items() if isinstance(name, str)}


def test_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[object] = value
    return [item for item in items if isinstance(item, str)]


def not_judged(env: Mapping[str, str], reason: str) -> None:
    if target := env.get("GATE_RUNNER_UNJUDGED"):
        path = Path(target)
        recorded = set(path.read_text(encoding="utf-8").splitlines()) if path.is_file() else set()
        fresh = [line for line in dict.fromkeys(reason.splitlines()) if line and line not in recorded]
        if fresh:
            with path.open("a", encoding="utf-8") as output:
                output.write("\n".join(fresh) + "\n")


def failures(path: Path, outcome: RunResult | None) -> dict[str, object]:
    if outcome is None or outcome.stopped or not path.is_file():
        return {}
    return json_object(json.loads(path.read_text(encoding="utf-8")))


class SuiteReceipts(Protocol):
    def record(self, name: str, key: str) -> tuple[str, ...]: ...
    def record_failure(self, name: str, key: str, ids: list[str]) -> None: ...
    def discard(self, key: str) -> None: ...


@dataclass(frozen=True)
class SuiteResults:
    passed: set[str]
    failed: dict[str, object]
    not_judged: str = ""
    collect_only: bool = False

    @classmethod
    def read(cls, path: Path, outcome: RunResult | None) -> Self:
        named = set(path.read_text(encoding="utf-8").split("\n")[:-1]) if path.is_file() else set[str]()
        pending = path.with_suffix(".unjudged")
        reason = pending.read_text(encoding="utf-8") if pending.is_file() else ""
        return cls(named, failures(path.with_suffix(".failures.json"), outcome), reason, path.with_suffix(".collect_only").is_file())

    def record(self, receipts: SuiteReceipts, todo: Sequence[tuple[str, str]], outcome: RunResult, notice: Callable[[str], None]) -> None:
        if self.collect_only:
            notice("no test ran (collect-only), nothing recorded")
            return
        for path, key in todo:
            if key and self.not_judged:
                receipts.discard(key)
            if key and not self.not_judged and (outcome.ok or path in self.passed):
                if prior_ids := receipts.record(path, key):
                    notice(f"flake: {path} passed on unchanged inputs after failing: " + ", ".join(prior_ids))
            elif key and not self.not_judged and not outcome.stopped and (ids := test_ids(self.failed.get(path))):
                receipts.record_failure(path, key, ids)
