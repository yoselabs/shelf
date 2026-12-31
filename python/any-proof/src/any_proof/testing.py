from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from any_proof.runner import RunResult

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 32


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@dataclass
class Fake:
    handler: Callable[[Sequence[str], Path, Mapping[str, str]], RunResult]
    calls: list[tuple[str, str]] = field(default_factory=list)

    def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str], timeout: float) -> RunResult:  # noqa: ARG002
        self.calls.append((env["EVIDENCE_PHASE"], env["EVIDENCE_COMMIT"]))
        return self.handler(argv, cwd, env)


def shot(name: str = "page.png") -> Callable[[Sequence[str], Path, Mapping[str, str]], RunResult]:
    def handler(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> RunResult:  # noqa: ARG001
        (Path(env["EVIDENCE_OUT"]) / name).write_bytes(PNG)
        return RunResult(0, f"{name}\tcase=default\tviewport=1280x800\n", "captured\n")

    return handler
