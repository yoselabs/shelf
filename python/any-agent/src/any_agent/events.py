from any_agent._json import Json, record
from any_agent.context import ContextUsage
from any_agent.tool_call import tool_name


@record
class Started:
    ref: str


@record
class Cmd:
    id: str | None
    text: str
    cwd: str | None = None
    prov: bool = False


@record
class CmdEnd:
    id: str | None
    text: str
    exit: int | None
    out: str | None = None
    secs: float | None = None


@record
class Tool:
    id: str | None
    name: str
    arg: str = ""
    prov: bool = False
    paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", tool_name(self.name))

    @property
    def path(self) -> str | None:
        return self.paths[0] if self.paths else None


@record
class ToolEnd:
    id: str | None
    name: str
    arg: str = ""
    out: str | None = None
    secs: float | None = None
    paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", tool_name(self.name))

    @property
    def path(self) -> str | None:
        return self.paths[0] if self.paths else None


@record
class Msg:
    text: str
    final: bool = True


@record
class Think:
    text: str


@record
class Tokens:
    in_: int | None
    cached: int | None
    out: int | None
    context: ContextUsage | None = None
    cache_write: int | None = None
    reasoning: int | None = None


@record
class TurnDone:
    usage: Tokens | None


@record
class Stall:
    secs: float


@record
class HarnessError:
    text: str
    http_status: int | None = None
    kind: str = "error"


@record
class Reconnecting:
    n: int
    of: int
    text: str = ""


@record
class WaitingForNetwork:
    text: str = ""


@record
class RateLimit:
    until: float | None = None


@record
class Denied:
    tool: str
    input: dict[str, Json]
    kind: str = "policy"
    reason: str = ""


@record
class Unknown:
    type: str


HarnessEvent = (
    Started
    | Cmd
    | CmdEnd
    | Tool
    | ToolEnd
    | Msg
    | Think
    | Tokens
    | TurnDone
    | Stall
    | HarnessError
    | Reconnecting
    | WaitingForNetwork
    | RateLimit
    | Denied
    | Unknown
    | ContextUsage
)
