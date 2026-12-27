from collections.abc import Mapping
from dataclasses import field
from pathlib import Path
from typing import Protocol

from any_agent import events as ev
from any_agent._json import Json, mutable, record
from any_agent.access import AccessPolicy
from any_agent.context import ContextUsage
from any_agent.events import HarnessEvent
from any_agent.quota import QuotaReading, RateLimit
from any_agent.rollout import RolloutTurn
from any_agent.usage import Usage, usage_of
from any_agent.watch import Limits


def word(name: str, value: str) -> str:
    if not value or value.startswith("-") or not value.isprintable() or any(c.isspace() for c in value):
        msg = f"{name} must be one printable word that does not start with '-'"
        raise ValueError(msg)
    return value


@record
class LaunchInputs:
    exe: str
    cwd: str
    model: str
    effort: str
    prompt: str
    env: dict[str, str] = field(repr=False)
    schema: str | None = None
    resume: str | None = None
    sandbox: str = ""
    out_file: str = ""
    access: list[str] = field(default_factory=list)
    isolation: list[str] = field(default_factory=list)
    session: str = ""
    system: str = ""
    settings: str = ""
    write: bool = False
    auth: str = "subscription"
    api_key_env: str = "ANTHROPIC_API_KEY"
    budget_usd: float | None = None
    sealed: bool = False
    read_roots: tuple[str, ...] = ()
    access_policy: AccessPolicy | None = None
    engine_only: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name, value in (("model", self.model), ("effort", self.effort)):
            if value:
                word(name, value)
        if self.resume is not None:
            word("resume", self.resume)


@record
class LaunchSpec:
    argv: list[str]
    env: dict[str, str] = field(repr=False)
    cwd: str
    stdin: str


@mutable
class Evidence:
    ref: str | None = None
    context: ContextUsage | None = None
    rate_limits: tuple[RateLimit, ...] = ()
    last: str = ""
    tokens: dict[str, Json] | None = None
    cumulative: dict[str, Json] | None = None
    turns: int = 0
    requests: int = 0
    last_total: list[int] = field(default_factory=list)
    work: bool = False
    error: str = ""
    transient: str = ""
    net_at: float | None = None
    denials: list[ev.Denied] = field(default_factory=list)
    final: dict[str, Json] | None = None
    model: str = ""
    harness_version: str = ""
    effort: str = ""
    steps: list[dict[str, Json]] = field(default_factory=list)
    refusal: str = ""


@mutable
class Summary:
    text: str = ""
    context: ContextUsage | None = None
    rate_limits: tuple[RateLimit, ...] = ()
    rc: int | None = None
    res: dict[str, Json] = field(default_factory=dict)
    vendor: str = ""
    stderr: str = ""
    work: bool = False
    check: bool = True
    stands: bool = False
    warnings: list[str] = field(default_factory=list)
    tail: str = ""
    data: Json = None
    facts: dict[str, Json] = field(default_factory=dict)
    cost: float | None = None
    model: str = ""
    harness_version: str = ""
    harness: str = ""
    effort: str = ""
    refusal: str = ""

    def usage(self) -> Usage | None:
        return usage_of(self.res)


class Quiet:
    @property
    def log_dir(self) -> Path | None:
        return None

    def echoes_input(self, line: str) -> bool:
        return False

    def parse_log_line(self, line: str) -> list[HarnessEvent]:
        return []

    def cleanup(self) -> None:
        pass

    def export(self, env: dict[str, str]) -> None:
        pass

    def effort_levels(self, model: str) -> tuple[str, ...] | None:
        return None

    observation_only = True

    def quota(self, env: Mapping[str, str], days: int, *, refresh: bool = False) -> tuple[QuotaReading, ...]:
        return ()

    def turns(self, path: Path) -> tuple[RolloutTurn, ...]:
        return ()


class Harness(Protocol):
    kind: str
    limits: Limits
    observation_only: bool

    @property
    def secret_event(self) -> type | tuple[type, ...] | None: ...

    def quota(self, env: Mapping[str, str], days: int, *, refresh: bool = False) -> tuple[QuotaReading, ...]: ...

    def turns(self, path: Path) -> tuple[RolloutTurn, ...]: ...

    evidence: Evidence

    @property
    def log_dir(self) -> Path | None: ...

    def launch_spec(self, i: LaunchInputs) -> LaunchSpec: ...

    def parse_line(self, line: str) -> list[HarnessEvent]: ...

    def parse_log_line(self, line: str) -> list[HarnessEvent]: ...

    def echoes_input(self, line: str) -> bool: ...

    def cleanup(self) -> None: ...

    def export(self, env: dict[str, str]) -> None: ...

    def effort_levels(self, model: str) -> tuple[str, ...] | None: ...

    def summary(self, rc: int | None, out: str, err: str, stop: str | None, timed_out: bool) -> Summary: ...

    def vendor_error(self, rc: int | None) -> str: ...

    def transcript(self, ref: str | None) -> str | None: ...

    def login_probe(self, timeout: float) -> tuple[bool | None, str]: ...
