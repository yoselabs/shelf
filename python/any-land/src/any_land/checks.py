from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from any_proc.run import call

from any_land.model import CheckJob, CheckResult

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["CommandChecks"]

_TAIL = 20000
_MERGE_STREAMS = ("sh", "-c", 'exec "$@" 1>&2', "sh")


@dataclass(frozen=True)
class CommandChecks:
    env: Mapping[str, str] = field(default_factory=dict)
    timeout_s: float = 3600.0

    def run(self, job: CheckJob, /) -> CheckResult:
        if not job.argv:
            return CheckResult(ok=False, report=f"the policy names no {job.tier} command")
        done = call([*_MERGE_STREAMS, *job.argv], env=dict(self.env) or None, cwd=job.path, timeout=self.timeout_s)
        if done.timed_out:
            return CheckResult(ok=False, report=f"timed out after {self.timeout_s:.0f}s")
        return CheckResult(ok=done.returncode == 0, report=done.stderr[-_TAIL:])
