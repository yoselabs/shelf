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
    kind: str
    version: str
    model: str = ""

    def __post_init__(self) -> None:
        if not self.kind or not _is_version(self.version):
            msg = "a pin needs the harness kind and an exact dotted version"
            raise ValueError(msg)


class HarnessDriftError(AnyAgentError):
    def __init__(self, pin: HarnessPin, found: str, what: str = "version") -> None:
        pinned = pin.version if what == "version" else pin.model
        super().__init__(f"{pin.kind} {what} drifted: pinned {pinned}, found {found}")
        self.pin, self.found = pin, found


class CanaryError(AnyAgentError):
    def __init__(self, pin: HarnessPin, reason: str, detail: str) -> None:
        super().__init__(f"{pin.kind} {pin.version} canary failed: {reason}: {detail}")
        self.pin, self.reason, self.detail = pin, reason, detail


def _is_version(token: str) -> bool:
    parts = token.split(".")
    return len(parts) >= 3 and all(p.isdigit() for p in parts)


def parse_version(text: str) -> str | None:
    for raw in text.split():
        token = raw.strip("()[],;v")
        if _is_version(token):
            return token
    return None


def installed_version(exe: str, env: Mapping[str, str], timeout: float = VERSION_TIMEOUT_S) -> str | None:
    r = stream_proc.capture([exe, "--version"], env=env, timeout=timeout)
    return None if r.timed_out or r.exit != 0 else parse_version(r.text + r.err_text)


def require_pin(pin: HarnessPin, exe: str, env: Mapping[str, str]) -> str:
    found = installed_version(exe, env)
    if found != pin.version:
        raise HarnessDriftError(pin, found or "no version reported")
    return pin.version


def check_stream(pin: HarnessPin, summary: Summary) -> None:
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
