import json
import math
import shlex
from collections.abc import Iterable
from dataclasses import replace
from pathlib import PurePath
from typing import Literal

from any_agent import events as ev
from any_agent._json import Json, opt_int, opt_str, record
from any_agent.command import CommandReason, ExitMeaning, command_exit

Kind = Literal["command", "tool", "message", "think", "error", "waiting"]
State = Literal["running", "finished"]
KINDS: tuple[Kind, ...] = ("command", "tool", "message", "think", "error", "waiting")
STATES: tuple[State, ...] = ("running", "finished")
ID_CAP = 200
MS_MAX = 10**12
CAPS: dict[str, int] = {"command": 600, "tool": 300, "message": 2000, "think": 2000, "error": 500, "waiting": 200}


@record
class Activity:
    kind: Kind
    state: State
    at: float
    text: str
    id: str | None = None
    name: str = ""
    waited_ms: int | None = None
    duration_ms: int | None = None
    exit_code: int | None = None
    output: str | None = None
    output_truncated: bool = False
    reason: CommandReason | None = None
    module: str | None = None

    @property
    def exit_meaning(self) -> ExitMeaning | None:
        return None if self.reason is None else ExitMeaning(reason=self.reason, module=self.module)


def fold_commands(activities: Iterable[Activity]) -> tuple[Activity, ...]:
    commands: dict[str | int, Activity] = {}
    for index, item in enumerate(activities):
        if item.kind == "command":
            commands[item.id or index] = item
    return tuple(item for item in commands.values() if item.state == "finished")


def _cut(kind: str, text: str) -> str:
    cap = CAPS[kind]
    if kind == "command" and len(text) > cap:
        return text[:300] + "\n…\n" + text[-(cap - 303) :]
    return text if len(text) <= cap else text[: cap - 1] + "…"


def shown(command: str) -> str:
    try:
        words = shlex.split(command)
    except ValueError:
        return command
    return words[2] if len(words) == 3 and PurePath(words[0]).name in ("bash", "sh", "zsh") and words[1] in ("-c", "-lc") else command


def _ms(seconds: float) -> int:
    return max(0, round(seconds * 1000))


class Timeline:
    def __init__(self, scope: str = "", *, output_cap: int = 1500) -> None:
        if output_cap <= 0:
            msg = "output_cap must be positive"
            raise ValueError(msg)
        self._output_cap = output_cap
        self._scope = scope
        self._open: dict[str, tuple[float, int | None]] = {}
        self._end: float | None = None
        self._count = 0

    def _waited(self, now: float) -> int | None:
        return None if self._end is None else _ms(now - self._end)

    def _begin(self, kind: Kind, ident: str | None, now: float, text: str, name: str = "") -> Activity:
        self._count += 1
        key = self._scope + (ident or f"n{self._count}")
        waited = self._waited(now)
        self._open[key] = (now, waited)
        return Activity(kind=kind, state="running", at=now, text=_cut(kind, text), id=key, name=name, waited_ms=waited)

    def _finish(
        self, kind: Kind, ident: str | None, now: float, text: str, secs: float | None, name: str = "", exit_code: int | None = None
    ) -> Activity:
        ident = self._scope + ident if ident else None
        started, waited = self._open.pop(ident, (None, None)) if ident else (None, None)
        self._end = now
        took = _ms(secs) if secs is not None else None if started is None else _ms(now - started)
        return Activity(
            kind=kind,
            state="finished",
            at=now if started is None else started,
            text=_cut(kind, text),
            id=ident,
            name=name,
            waited_ms=waited,
            duration_ms=took,
            exit_code=exit_code,
        )

    def _once(self, kind: Kind, now: float, text: str) -> Activity:
        found = Activity(kind=kind, state="finished", at=now, text=_cut(kind, text), waited_ms=self._waited(now))
        self._end = now
        return found

    def add(self, event: ev.HarnessEvent, now: float) -> list[Activity]:
        found: Activity | None = None
        match event:
            case ev.Cmd():
                found = self._begin("command", event.id, now, shown(event.text))
            case ev.CmdEnd():
                meaning = command_exit(event.text, event.exit, event.out)
                found = replace(
                    self._finish("command", event.id, now, shown(event.text), event.secs, exit_code=event.exit),
                    output=None if event.out is None else event.out[-self._output_cap :],
                    output_truncated=event.out is not None and len(event.out) > self._output_cap,
                    reason=None if meaning is None else meaning.reason,
                    module=None if meaning is None else meaning.module,
                )
            case ev.Tool():
                found = self._begin("tool", event.id, now, event.arg, event.name)
            case ev.ToolEnd():
                found = self._finish("tool", event.id, now, event.arg, event.secs, event.name)
            case ev.Msg() if event.text.strip():
                found = self._once("message", now, event.text)
            case ev.Think() if event.text.strip():
                found = self._once("think", now, event.text)
            case ev.HarnessError():
                found = self._once("error", now, event.text)
            case ev.Reconnecting() | ev.WaitingForNetwork():
                found = self._once("waiting", now, event.text or "waiting for the network")
            case ev.Stall():
                found = self._once("waiting", now, f"no output for {round(event.secs)} s")
        return [] if found is None else [found]


def encode(a: Activity) -> str:
    optional: tuple[tuple[str, Json], ...] = (
        ("id", a.id and a.id[:ID_CAP]),
        ("n", a.name[:ID_CAP]),
        ("w", a.waited_ms),
        ("d", a.duration_ms),
        ("x", a.exit_code),
        ("module", a.module),
    )
    fields: dict[str, Json] = {"k": a.kind, "s": a.state, "at": a.at, "t": a.text}
    fields.update({k: v for k, v in optional if v not in (None, "")})
    if a.output is not None:
        fields["out"] = a.output
    if a.output_truncated:
        fields["out_cut"] = True
    if a.reason is not None:
        fields["reason"] = a.reason
    return json.dumps(fields, separators=(",", ":"))


def _count(x: Json) -> int | None:
    if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x):
        return None
    return min(max(round(x), 0), MS_MAX)


def decode(line: str) -> Activity | None:
    try:
        raw = json.loads(line)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    kind, state, at, body = raw.get("k"), raw.get("s"), raw.get("at"), raw.get("t")
    if kind not in KINDS or state not in STATES or not isinstance(at, int | float) or isinstance(at, bool) or not isinstance(body, str):
        return None
    try:
        when = float(at)
    except OverflowError:
        return None
    if not math.isfinite(when):
        return None
    return Activity(
        kind=kind,
        state=state,
        at=when,
        text=body,
        id=(opt_str(raw.get("id")) or "")[:ID_CAP] or None,
        name=(opt_str(raw.get("n")) or "")[:ID_CAP],
        waited_ms=_count(raw.get("w")),
        duration_ms=_count(raw.get("d")),
        exit_code=opt_int(raw.get("x")),
        output=opt_str(raw.get("out")),
        output_truncated=raw.get("out_cut") is True,
        reason=next((reason for reason in CommandReason if reason == raw.get("reason")), None),
        module=opt_str(raw.get("module")),
    )
