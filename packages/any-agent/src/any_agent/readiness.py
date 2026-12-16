"""Executable, version, login and vendor evidence before a harness launch."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from child_env import NotFound, find

from any_agent._json import record
from any_agent.harnesses.claude import ClaudeHarness
from any_agent.harnesses.opencode import OpenCodeHarness
from any_agent.harnesses.opencode_sandbox import preflight
from any_agent.harnesses.pi import PiHarness
from any_agent.pin import HarnessPin, installed_version
from any_agent.version import PI_PIN
from any_agent.version_check import FetchVersion, check_version, fetch_latest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from any_agent.protocol import Harness
    from any_agent.version import HarnessVersion


@record
class LoginState:
    """Unknown login is evidence in its own right, never encoded in diagnostic words."""

    state: Literal["ok", "unverified", "not_ready"]
    reason: str


@record
class Readiness:
    """Prelaunch evidence. Unverified is not an admission decision or an authenticated canary."""

    state: Literal["ready", "unverified", "not_ready"]
    reason: str = ""
    stage: Literal["executable", "version", "sandbox", "preflight", "login", "vendor"] | None = None
    executable: str | None = None
    version: str | None = None
    harness_version: HarnessVersion | None = None
    login: LoginState = LoginState(state="unverified", reason="not probed")


def _sandbox_problem(harness: OpenCodeHarness) -> tuple[Literal["sandbox", "preflight"], str] | None:
    if not harness.supported():
        return "sandbox", "command sandbox unavailable"
    if problem := preflight():
        return "preflight", problem
    return None


def _provider_readiness(
    harness: Harness,
    env: Mapping[str, str],
    model: str,
    timeout: float,
    result: Readiness,
    auth: str,
    api_key_env: str,
) -> Readiness:
    ok, reason = (
        harness.login_probe(timeout, env=env, auth=auth, api_key_env=api_key_env)
        if isinstance(harness, ClaudeHarness)
        else harness.login_probe(timeout)
    )
    login = LoginState(state="ok" if ok is True else "not_ready" if ok is False else "unverified", reason=reason)
    result = replace(result, login=login)
    if ok is not True:
        return replace(result, state="not_ready" if ok is False else "unverified", stage="login", reason=reason)
    if isinstance(harness, OpenCodeHarness) and harness.profile.price == "free" and not harness.free_model_ok(model, dict(env)):
        return replace(result, state="not_ready", stage="vendor", reason="exact free model unavailable or no longer free")
    return result


def readiness(
    harness: Harness,
    env: Mapping[str, str],
    *,
    model: str = "",
    auth: str = "subscription",
    api_key_env: str = "ANTHROPIC_API_KEY",
    pin: HarnessPin | None = None,
    timeout: float = 5.0,
    fetch: FetchVersion = fetch_latest,
) -> Readiness:
    """Probe without a model request. PI requires its bundled pin; other exact pins are caller supplied.

    No pin means the reported version is evidence, not a compatibility claim. OpenCode requires its command sandbox,
    vendor preflight and (for a free profile) the exact zero-price model. Login None remains unverified for every harness;
    the caller owns whether that evidence is sufficient. Unexpected programming failures propagate.
    `harness_version` is advisory: a cached public release check (injected `fetch`) never changes admission.
    Claude's `auth` and `api_key_env` must match LaunchInputs; the supplied env is used for both credential lanes.
    """
    if pin is not None and pin.kind != harness.kind:
        msg = "pin kind must match harness kind"
        raise ValueError(msg)
    if pin is None and isinstance(harness, PiHarness):
        pin = HarnessPin(kind="pi", version=PI_PIN)
    try:
        exe = harness.find_exe() if isinstance(harness, OpenCodeHarness) else str(find(harness.kind, env).path)
    except (NotFound, OSError) as exc:
        return Readiness(state="not_ready", stage="executable", reason=str(exc))
    try:
        version = installed_version(exe, env, timeout)
    except OSError as exc:
        return Readiness(state="not_ready", stage="version", executable=exe, reason=str(exc))
    versions = check_version(harness.kind, version, env, fetch=fetch, timeout=min(timeout, 1.0))
    if pin is not None and version != pin.version:
        return Readiness(
            state="not_ready",
            stage="version",
            executable=exe,
            version=version,
            harness_version=versions,
            reason=f"{pin.kind} version drifted: pinned {pin.version}, found {version or 'no version reported'}",
        )
    if isinstance(harness, OpenCodeHarness):
        harness.exe = exe
        if issue := _sandbox_problem(harness):
            stage, reason = issue
            return Readiness(state="not_ready", stage=stage, executable=exe, version=version, harness_version=versions, reason=reason)
    return _provider_readiness(
        harness,
        env,
        model,
        timeout,
        Readiness(state="ready", executable=exe, version=version, harness_version=versions),
        auth,
        api_key_env,
    )
