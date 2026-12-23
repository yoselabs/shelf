"""The Harness Protocol: everything known about one agent CLI lives in one class that implements it.

A harness builds the launch (argv, env, stdin), turns each line of the CLI's output into HarnessEvents ONCE, keeps the facts those lines
established (`evidence`), finds the transcript and probes the login. It knows nothing of lanes, state, holds or a router.
"""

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
    """`value` when it is one printable word that does not start with `-`, else ValueError naming `name` (a value, never a flag)."""
    if not value or value.startswith("-") or not value.isprintable() or any(c.isspace() for c in value):
        msg = f"{name} must be one printable word that does not start with '-'"
        raise ValueError(msg)
    return value


@record
class LaunchInputs:
    """What the router decided and the run needs, for one launch."""

    exe: str
    cwd: str
    model: str
    effort: str
    prompt: str  # task text on stdin
    env: dict[str, str] = field(repr=False)
    schema: str | None = None  # path of the JSON Schema file
    resume: str | None = None
    sandbox: str = ""  # codex
    out_file: str = ""  # codex
    access: list[str] = field(default_factory=list)  # codex: the caller's fixed sandbox and network flags
    isolation: list[str] = field(default_factory=list)  # codex: skills turned off by path
    session: str = ""  # fresh session id; Claude renders a UUID with dashes, Pi passes it through; resume is opaque
    system: str = ""  # harness places instructions: native system/developer slot, or appended to OpenCode's stdin
    settings: str = ""  # claude: --settings JSON (the PreToolUse guard)
    write: bool = False  # claude, opencode: may the worker edit
    auth: str = "subscription"  # claude: subscription login or the api_key_env credential
    api_key_env: str = "ANTHROPIC_API_KEY"  # caller's credential variable NAME, never the key
    budget_usd: float | None = None  # claude: native --max-budget-usd
    sealed: bool = False  # claude, codex: a pure completion: only `system` and `prompt` reach the model; see any_agent.sealed
    read_roots: tuple[str, ...] = ()  # claude: additionalDirectories; opencode: folders outside cwd a write step may read
    access_policy: AccessPolicy | None = None  # claude: ClaudeAccess, codex: CodexAccess; None = defaults, see access.py
    engine_only: tuple[str, ...] = ()  # opencode: recipes only the caller runs, denied in the bash permission rules of a write step

    def __post_init__(self) -> None:
        """`model`, `effort` and `resume` become argv words, so each is one printable word that does not start with `-` (never free
        text, never a flag): `model` and `effort` may be "" (the CLI's default), `resume` is None or a real reference."""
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
    """The facts a stream established, for the supervisor and the classifier."""

    ref: str | None = None
    context: ContextUsage | None = None
    rate_limits: tuple[RateLimit, ...] = ()
    last: str = ""  # the last agent message
    tokens: dict[str, Json] | None = None
    cumulative: dict[str, Json] | None = None  # the thread's running total on a resume
    turns: int = 0
    requests: int = 0  # model requests (one request, its reply): one usage record each, counted apart from the turn/completion tracking
    last_total: list[int] = field(
        default_factory=list
    )  # codex: the running total of the last usage record, so a repeated record is not a new request
    work: bool = False  # a command, edit, tool call or message finished
    error: str = ""  # the harness's own failure text
    transient: str = ""  # a retry in progress ("Reconnecting... 2/5", "waiting for network")
    net_at: float | None = None  # monotonic time the harness began waiting for the network; None = the stream moves
    denials: list[ev.Denied] = field(default_factory=list)  # what the harness or its reviewer refused, in order
    final: dict[str, Json] | None = None  # claude: the first `result` event
    model: str = ""  # the model id that actually answered (resolved, not the requested alias); "" = the stream did not say
    harness_version: str = ""  # the CLI's own version; "" = the stream did not say
    effort: str = ""  # the reasoning effort the launch asked for ("" = none, the CLI's default); a stream that reports its own wins
    # raw usage the harness reported per request or step (claude: usage, opencode: {tokens, cost})
    steps: list[dict[str, Json]] = field(default_factory=list)


@mutable
class Summary:
    """What a finished stream says, for the one place that settles a run: the answer text, the result fields the harness owns, and the
    inputs of the outcome ladder."""

    text: str = ""
    context: ContextUsage | None = None
    rate_limits: tuple[RateLimit, ...] = ()
    rc: int | None = None
    res: dict[str, Json] = field(default_factory=dict)  # ref, tokens, turns, started, partial, acct
    vendor: str = ""  # the CLI's own error text (never the model's answer)
    stderr: str = ""  # the stderr the ladder may read
    work: bool = False  # the worker did something before it failed
    check: bool = True  # classify even when rc == 0
    stands: bool = False  # an answer we stopped after stays an answer
    warnings: list[str] = field(default_factory=list)  # kept when the run is otherwise clean
    tail: str = ""  # what an unexplained exit quotes
    data: Json = None  # the harness's own structured answer (claude --json-schema), else the caller parses `text`
    facts: dict[str, Json] = field(default_factory=dict)  # measured facts for the ladder (http_status)
    cost: float | None = None
    model: str = ""  # the model id that actually answered (resolved, not the requested alias); "" = the harness cannot tell
    harness_version: str = ""  # the CLI's own version; "" = the harness cannot tell
    harness: str = ""  # the CLI's name (`Harness.kind`: claude, codex, opencode)
    effort: str = ""  # the reasoning effort the run used: what the CLI reports (codex rollout), else what the launch asked for; "" = none

    def usage(self) -> Usage | None:
        """The run's token and request counts from `res`, typed; None when the harness reported none. A count it left out is None, not 0."""
        return usage_of(self.res)


class Quiet:
    """What a harness with no log to watch, no per-run files and no export leaves at its default."""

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
        """The reasoning-effort levels `model` accepts, read from local files only; None = this harness cannot tell (accept anything)."""
        return None

    observation_only = True

    def quota(self, env: Mapping[str, str], days: int, *, refresh: bool = False) -> tuple[QuotaReading, ...]:
        """Native quota discovery; unsupported harnesses have no readings."""
        return ()

    def turns(self, path: Path) -> tuple[RolloutTurn, ...]:
        """Native model requests and measured intervals; unsupported harnesses have none."""
        return ()


class Harness(Protocol):
    kind: str
    limits: Limits  # the CLI's measured first-event and silence deadlines and its answer grace
    observation_only: bool  # stream events are after execution; authorization belongs to synchronous policy hooks

    @property
    def secret_event(self) -> type | tuple[type, ...] | None:
        """The event the caller's policy checks for secret paths (no PreToolUse hook under this CLI); None = the CLI blocks it itself"""
        ...

    def quota(self, env: Mapping[str, str], days: int, *, refresh: bool = False) -> tuple[QuotaReading, ...]: ...

    def turns(self, path: Path) -> tuple[RolloutTurn, ...]: ...

    evidence: Evidence

    @property
    def log_dir(self) -> Path | None:
        """A log of the CLI's own the supervisor watches for a limit it retries forever."""
        ...

    def launch_spec(self, i: LaunchInputs) -> LaunchSpec: ...

    def parse_line(self, line: str) -> list[HarnessEvent]: ...

    def parse_log_line(self, line: str) -> list[HarnessEvent]: ...

    def echoes_input(self, line: str) -> bool: ...

    def cleanup(self) -> None: ...

    def export(self, env: dict[str, str]) -> None: ...

    def effort_levels(self, model: str) -> tuple[str, ...] | None:
        """The reasoning-effort levels `model` accepts (the values of `LaunchInputs.effort`), in the CLI's order; None = unknown, no
        network and no process: local files only. An empty `model` asks for the CLI's default model."""
        ...

    def summary(self, rc: int | None, out: str, err: str, stop: str | None, timed_out: bool) -> Summary: ...

    def vendor_error(self, rc: int | None) -> str: ...

    def transcript(self, ref: str | None) -> str | None: ...

    def login_probe(self, timeout: float) -> tuple[bool | None, str]: ...
