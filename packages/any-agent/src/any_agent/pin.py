"""Pin the harness CLI's version and fail loud on drift.

A CLI's behaviour (its stream shapes, its flags, its words) moves on point releases, so a claim about what a harness does holds only for
the version it was checked against. A minimum-version guard would let drift pass as green; a pin names both versions and raises. The cost
cap of a run only detects overspend after the fact: a pin and a canary are what stop a drifted CLI before a long run.

`installed_version(exe, env)` asks the binary (never a package pin, which describes another artifact). `require_pin` raises
`HarnessDriftError` when it differs; `check_stream` does the same with the version a finished run's stream reported; `canary` runs one cheap
real request under the pin and raises `CanaryError` unless it ends clean.
"""

from collections.abc import Callable, Mapping

import stream_proc

from any_agent._json import record
from any_agent.classify import classify
from any_agent.errors import AnyAgentError
from any_agent.protocol import Harness, LaunchInputs, LaunchSpec, Summary
from any_agent.supervisor import RunHooks, RunOutcome, run

VERSION_TIMEOUT_S = 15.0
CANARY_TIMEOUT_S = 120.0
CANARY_PROMPT = "Reply with exactly: OK"


@record
class HarnessPin:
    """The CLI a claim was checked against: `kind` (`Harness.kind`), its exact `version`, and the `model` it answers with if pinned too."""

    kind: str
    version: str
    model: str = ""

    def __post_init__(self) -> None:
        if not self.kind or not _is_version(self.version):
            msg = "a pin needs the harness kind and an exact dotted version"
            raise ValueError(msg)


class HarnessDriftError(AnyAgentError):
    """The CLI is not the pinned one (or does not say). Names both: re-verify and move the pin, or install the pinned version."""

    def __init__(self, pin: HarnessPin, found: str, what: str = "version") -> None:
        pinned = pin.version if what == "version" else pin.model
        super().__init__(f"{pin.kind} {what} drifted: pinned {pinned}, found {found}")
        self.pin, self.found = pin, found


class CanaryError(AnyAgentError):
    """The canary request did not end clean: `reason` is the ladder's reason, `detail` its words."""

    def __init__(self, pin: HarnessPin, reason: str, detail: str) -> None:
        super().__init__(f"{pin.kind} {pin.version} canary failed: {reason}: {detail}")
        self.pin, self.reason, self.detail = pin, reason, detail


def _is_version(token: str) -> bool:
    parts = token.split(".")
    return len(parts) >= 3 and all(p.isdigit() for p in parts)  # major.minor.patch


def parse_version(text: str) -> str | None:
    """The first dotted number in what `--version` printed ("2.1.225 (Claude Code)", "codex-cli 0.12.3"), or None."""
    for raw in text.split():
        token = raw.strip("()[],;v")
        if _is_version(token):
            return token
    return None


def installed_version(exe: str, env: Mapping[str, str], timeout: float = VERSION_TIMEOUT_S) -> str | None:
    """Ask the binary: `exe --version`. None = it did not say (it failed, timed out or printed no version)."""
    r = stream_proc.capture([exe, "--version"], env=env, timeout=timeout)
    return None if r.timed_out or r.exit != 0 else parse_version(r.text + r.err_text)


def require_pin(pin: HarnessPin, exe: str, env: Mapping[str, str]) -> str:
    """The pinned version when the binary reports it; else `HarnessDriftError` (a binary that does not say its version drifted too)."""
    found = installed_version(exe, env)
    if found != pin.version:
        raise HarnessDriftError(pin, found or "no version reported")
    return pin.version


def check_stream(pin: HarnessPin, summary: Summary) -> None:
    """After a run: raise `HarnessDriftError` when the stream reported another version, or another model than a pinned one. What the
    stream does not say ("") passes: the harness could not tell, which `require_pin` already covered."""
    if summary.harness_version and summary.harness_version != pin.version:
        raise HarnessDriftError(pin, summary.harness_version)
    if pin.model and summary.model and summary.model != pin.model:
        raise HarnessDriftError(pin, summary.model, "model")


def canary(
    harness: Harness,
    inputs: LaunchInputs,
    pin: HarnessPin,
    *,
    runner: Callable[[Harness, LaunchSpec, float, RunHooks | None], RunOutcome] = run,
    timeout: float = CANARY_TIMEOUT_S,
) -> RunOutcome:
    """Once per job, never per turn: the pinned version, then one real cheap request (`inputs`, whose prompt is the caller's: see
    `CANARY_PROMPT`) that must end with the ladder saying nothing is wrong and the stream agreeing with the pin. Raises
    `HarnessDriftError` or `CanaryError`; returns the outcome so its usage can be recorded. A credential that expired silently looks like
    a task the agent could not do, and the fixes are opposite: the canary says which."""
    require_pin(pin, inputs.exe, inputs.env)
    out = runner(harness, harness.launch_spec(inputs), timeout, None)
    s = out.summary
    verdict = classify(out.rc, s.vendor, s.stderr, out.timed_out, s.work, {}, harness=harness.kind)
    if verdict is not None:
        raise CanaryError(pin, verdict.reason, verdict.detail)
    if not s.text.strip():
        raise CanaryError(pin, "empty", "the canary request returned no answer")
    check_stream(pin, s)
    return out
