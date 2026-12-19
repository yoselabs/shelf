"""CodexHarness: `codex exec --json`. Its argv, its event parser (each line parsed once, into HarnessEvents and Evidence), its transcript
file and its login status."""

from __future__ import annotations

import contextlib
import json
import re
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, override

import stream_proc
from any_printable import one_line, strip_ansi
from app_dirs import tool_home
from child_env import NotFound, find

from any_agent import events as ev
from any_agent._json import Json, num, obj, objs, opt_int, opt_str, text
from any_agent.access import CodexAccess, refuse
from any_agent.harnesses import codex_quota
from any_agent.harnesses import codex_rollout as rollout
from any_agent.harnesses.codex_overlay import CodexOverlay
from any_agent.policy_hook import PolicyHook, deny
from any_agent.protocol import Evidence, LaunchInputs, LaunchSpec, Quiet, Summary
from any_agent.quota import quota_windows
from any_agent.rollout import RolloutTurn, rollout_turns
from any_agent.sealed import SealedDir
from any_agent.usage import count
from any_agent.watch import Limits

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from any_agent.quota import QuotaReading

RECONNECT_RE = re.compile(r"^\s*Reconnecting\.\.\.\s*(\d+)/(\d+)")  # codex retrying its stream: progress until n == of
LOGIN_URL_RE = re.compile(r"https://\S+")
LOGIN_CODE_RE = re.compile(r"\b[A-Z0-9]{4,}-[A-Z0-9]{4,}\b")
WAITING_RE = re.compile(r"^\s*Reconnecting\.\.\.\s*waiting for network", re.IGNORECASE)  # codex waits for the network by itself
STATUS_RE = re.compile(r"(?:last status|status|HTTP)\W{0,3}(\d{3})\b")
STATUS_4XX_RE = re.compile(
    r'"status":\s*4(?!29)\d\d'
)  # codex puts the HTTP status inside its error JSON; 429 is a limit, not a bad request
BAD_REQUEST_PATTERNS = (STATUS_4XX_RE.pattern, r"no rollout found for thread")  # a 4xx body, a --resume thread codex does not know
SHELL_ITEM = "command_execution"
TOOL_ITEMS = ("mcp_tool_call", "file_change", "web_search", "collab_tool_call")
WORK_ITEMS = (SHELL_ITEM, "file_change", "agent_message", "mcp_tool_call")  # a finished one of these: the worker did something


def http_status(text: str) -> int | None:
    """The HTTP status a failure names: the JSON body codex forwards ({"status": 400}) or "last status: 429"."""
    try:
        body = json.loads(text)
        code = body.get("status") if isinstance(body, dict) else None
        if isinstance(code, int):
            return code
    except ValueError:
        pass
    m = STATUS_RE.search(text)
    return int(m.group(1)) if m else None


def tool_parts(item: dict[str, Json]) -> tuple[str, str]:
    """(name, arg) of a non-shell item: an MCP call is `server.tool`, an edit lists its paths, a search keeps its query."""
    kind = text(item.get("type"))
    if kind == "mcp_tool_call":
        return text(item.get("server")) + "." + text(item.get("tool")), ""
    if kind == "file_change":
        return "edit", ", ".join(text(c.get("path")) for c in objs(item.get("changes")))
    return kind.split("_")[0], text(item.get("query"))


def tokens_of(u: ev.Tokens) -> dict[str, Json]:
    """The `Summary.res["tokens"]` shape of one usage; `reasoning` only when the stream reported it."""
    t: dict[str, Json] = {"in": u.in_, "cached": u.cached, "out": u.out}
    if u.reasoning is not None:
        t["reasoning"] = u.reasoning
    return t


def _invocation_tokens(total: dict[str, Json] | None, used: rollout.RolloutUsage | None, since: float) -> dict[str, Json] | None:
    if total is None or since == 0:
        return total
    delta: dict[str, Json] = {}
    for key, vendor_key in zip(("in", "cached", "out", "reasoning"), rollout.KEYS, strict=True):
        after = count(total.get(key))
        before = used.before[vendor_key] if used else None
        delta[key] = after - before if after is not None and before is not None and after >= before else None
    return delta


class CodexHarness(Quiet):
    kind = "codex"
    limits = Limits.for_harness("codex")
    secret_event = (ev.Cmd, ev.Tool, ev.ToolEnd)  # observation; synchronous prevention is CodexAccess.policy_hook
    EXE = "codex"

    def __init__(self, resume: str | None = None, clock: Callable[[], float] = time.monotonic, *, env: Mapping[str, str]) -> None:
        self.env = env  # where the program is looked for (PATH) and CODEX_HOME is read; never the process's
        self.clock = clock
        self.evidence = Evidence(ref=resume)
        self.out_file = ""
        self.overlay: CodexOverlay | None = None
        self.sealed_dir: SealedDir | None = None
        self.sealed_home: SealedDir | None = None
        self.sessions: Path | None = None  # where this run's rollout lives (CODEX_HOME of the launch, else the process's)
        self.began = time.time() if resume is not None else 0.0  # epoch seconds: earlier thread requests are not this run's

    @staticmethod
    def _home(env: Mapping[str, str]) -> Path:
        return tool_home("codex", "CODEX_HOME", env=env, home=Path(env["HOME"]) if env.get("HOME") else None)

    @override
    def quota(self, env: Mapping[str, str], days: int, *, refresh: bool = False) -> tuple[QuotaReading, ...]:
        """Newest quota report across the last `days` populated rollout dates; no account files are read."""
        saved = codex_quota.read(self._home(env) / "sessions", days)
        if refresh and (not saved or codex_quota.time.time() - max(r.at for r in saved) >= 300):
            return codex_quota.read_fresh(env) or saved
        return saved

    @override
    def turns(self, path: Path) -> tuple[RolloutTurn, ...]:
        return rollout_turns(path)

    @override
    def effort_levels(self, model: str) -> tuple[str, ...] | None:
        """The model's `supported_reasoning_levels` in CODEX_HOME/models_cache.json (codex's own model list); None when the file, the
        model or the list is missing or unreadable."""
        try:
            raw = json.loads((self._home(self.env) / "models_cache.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):  # lossy-ok: strictly decoded; an undecodable file is "cannot tell"
            return None
        for m in objs(obj(raw).get("models")):
            if m.get("slug") == model:
                cached = m.get("supported_reasoning_levels")
                if not isinstance(cached, list):
                    return None
                levels = tuple(opt_str(obj(x).get("effort")) or "" for x in cached)
                return levels if levels and all(levels) else None
        return None

    @override
    def cleanup(self) -> None:
        if self.sealed_home is not None:
            self.sealed_home.cleanup()
            self.sealed_home = None
        if self.sealed_dir is not None:
            self.sealed_dir.cleanup()
            self.sealed_dir = None
        if self.overlay is not None:
            self.overlay.cleanup()
            self.overlay = None

    # -- launch ----------------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _access(i: LaunchInputs) -> CodexAccess | None:
        """Refuse combinations that could discard the supplied hook or load unvetted sources."""
        access = i.access_policy
        if access is not None and not isinstance(access, CodexAccess):
            refuse("codex", access)
        hook = access.policy_hook if access is not None else None
        if hook is not None and i.sealed:
            msg = "sealed Codex launches cannot take a policy hook"
            raise ValueError(msg)
        if hook is not None and any(arg != "--skip-git-repo-check" for arg in [*i.access, *i.isolation]):
            msg = "policy hooks cannot combine with raw Codex flags except --skip-git-repo-check"
            raise ValueError(msg)
        return access

    def launch_spec(self, i: LaunchInputs) -> LaunchSpec:
        access = self._access(i)
        hook = access.policy_hook if access is not None else None
        if i.sealed:
            return self._sealed_spec(i)
        for name, value in (("exe", i.exe), ("cwd", i.cwd)):
            if not value.strip():
                msg = f"Codex {name} must not be empty"
                raise ValueError(msg)
        if i.resume is not None and not i.resume.strip():
            msg = "Codex resume must name an explicit session"
            raise ValueError(msg)
        self.out_file = i.out_file
        self.sessions = self._home({**self.env, **i.env}) / "sessions"
        self.began = time.time() if i.resume is not None else 0.0
        sandbox = str(access.sandbox) if access is not None else i.sandbox
        argv = [i.exe, "exec", *(["resume"] if i.resume is not None else [])]
        argv += ["-c", "developer_instructions=" + json.dumps(i.system)] if i.system else []
        if i.model:
            argv += ["-m", i.model]
        if i.effort:
            argv += ["-c", "model_reasoning_effort=" + json.dumps(i.effort)]
        self.evidence.effort = i.effort
        if sandbox:
            argv += ["-c", "sandbox_mode=" + json.dumps(sandbox)] if i.resume is not None else ["-s", sandbox]
        argv += (access.flags() + access.config() if access is not None else []) + i.access + i.isolation + ["--json"]
        if i.out_file:
            argv += ["-o", i.out_file]
        if i.schema:
            argv += ["--output-schema", i.schema]
        if i.resume is not None:
            argv.append(i.resume)
        argv.append("-")
        env = dict(i.env)
        if hook is not None:
            self.cleanup()
            self.overlay = CodexOverlay(self._home({**self.env, **i.env}))
            env["CODEX_HOME"] = str(self.overlay.root)
        return LaunchSpec(argv=argv, env=env, cwd=i.cwd, stdin=i.prompt)

    def _sealed_spec(self, i: LaunchInputs) -> LaunchSpec:
        """A completion with optional tools disabled and remaining calls denied synchronously (Codex 0.177.3)."""
        self.cleanup()
        self.sealed_dir = SealedDir("codex-sealed-")
        self.sealed_home = SealedDir("codex-sealed-home-")
        # Link authentication without reading it; no user hooks, skills, plugins or session storage are inherited.
        (self.sealed_home.path / "auth.json").symlink_to(self._home({**self.env, **i.env}) / "auth.json")
        self.out_file = str(self.sealed_dir.path / "answer.txt")
        argv = [i.exe, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--ephemeral"]
        argv += ["--model", i.model] if i.model else []
        argv += ["-c", "model_reasoning_effort=" + json.dumps(i.effort)] if i.effort else []
        self.evidence.effort = i.effort
        # apply_patch remains model-selected in 0.177.3; a blocking hook closes it even when the model exposes it.
        hook = PolicyHook(
            command=(sys.executable, "-I", "-c", "import sys; sys.stdout.write(sys.argv[1])", deny("sealed completion: tools disabled"))
        )
        argv += ["--dangerously-bypass-hook-trust", *hook.config()]
        for feature in (
            "shell_tool",
            "multi_agent",
            "multi_agent_v2",
            "image_generation",
            "browser_use",
            "browser_use_external",
            "in_app_browser",
            "apps",
            "goals",
            "memories",
            "recommended_plugins",
            "tool_suggest",
            "sleep_tool",
            "view_image",
        ):
            argv += ["-c", f"features.{feature}=false"]
        argv += ["-c", 'web_search="disabled"', "-c", "skills.include_instructions=false", "-c", "tools.update_plan.enabled=false"]
        argv += ["--output-schema", i.schema] if i.schema else []
        argv += ["--json", "-o", self.out_file, "-"]
        return LaunchSpec(argv=argv, env={**i.env, "CODEX_HOME": str(self.sealed_home.path)}, cwd=str(self.sealed_dir.path), stdin=i.prompt)

    # -- the event stream, parsed once -----------------------------------------------------------------------------------------------------
    def parse_line(self, line: str) -> list[ev.HarnessEvent]:
        try:
            raw = json.loads(line)
        except ValueError:
            return []
        if not isinstance(raw, dict):
            return []
        self.evidence.rate_limits += tuple(reading.rate_limit() for reading in quota_windows([raw]))
        usage = self._request_usage(raw)
        events: list[ev.HarnessEvent] = [usage] if usage else self._events(raw)
        self._note(raw, events)
        return events

    def _events(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        kind, item = text(raw.get("type")), obj(raw.get("item"))
        if kind in ("item.started", "item.completed", "item.updated") and item.get("type"):
            return self._item(kind, item)
        u = raw.get("usage")
        if kind == "turn.completed" and isinstance(u, dict):
            return [
                ev.TurnDone(
                    usage=ev.Tokens(
                        in_=opt_int(u.get("input_tokens")),
                        cached=opt_int(u.get("cached_input_tokens")),
                        out=opt_int(u.get("output_tokens")),
                        reasoning=opt_int(u.get("reasoning_output_tokens")),
                    )
                )
            ]
        if kind == "thread.started":
            thread = raw.get("thread_id")
            return [ev.Started(ref=thread)] if thread and isinstance(thread, str) else []
        if kind == "turn.started":
            return []
        if kind in ("turn.failed", "error"):
            return [self._failure(text(obj(raw.get("error")).get("message")) if kind == "turn.failed" else text(raw.get("message")))]
        return [ev.Unknown(type=kind[:60])]

    def _shell(self, kind: str, item: dict[str, Json], ident: str | None) -> list[ev.HarnessEvent]:
        cmd = text(item.get("command"))
        if kind == "item.updated":
            return []
        if kind != "item.completed":
            return [ev.Cmd(id=ident, text=cmd, cwd=opt_str(item.get("cwd")))]
        code = item.get("exit_code")
        out: list[ev.HarnessEvent] = [
            ev.CmdEnd(id=ident, text=cmd, exit=code if isinstance(code, int) else None, out=opt_str(item.get("aggregated_output")))
        ]
        if item.get("status") == "declined":  # the reviewer refused an escalation
            out.append(ev.Denied(tool="Bash", input={"command": item.get("command")}, reason="the reviewer declined the escalation"))
        return out

    def _request_usage(self, raw: dict[str, Json]) -> ev.Tokens | None:
        """A `token_count` record (top level, or the payload of an `event_msg`): one model request's usage. The same running total
        repeated is the same request."""
        rec = obj(raw.get("payload")) if raw.get("type") == "event_msg" else raw
        if text(rec.get("type")) != "token_count":
            return None
        info = obj(rec.get("info"))
        total, last = obj(info.get("total_token_usage")), obj(info.get("last_token_usage"))
        key = [int(num(total.get(k))) for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")]
        if not last or key == self.evidence.last_total:
            return None
        self.evidence.last_total = key
        return ev.Tokens(
            in_=opt_int(last.get("input_tokens")),
            cached=opt_int(last.get("cached_input_tokens")),
            out=opt_int(last.get("output_tokens")),
            reasoning=opt_int(last.get("reasoning_output_tokens")),
        )

    def _item(self, kind: str, item: dict[str, Json]) -> list[ev.HarnessEvent]:
        ity, ident, done = item["type"], opt_str(item.get("id")), kind == "item.completed"
        if ity == SHELL_ITEM:
            return self._shell(kind, item, ident)
        if ity in TOOL_ITEMS:
            name, arg = tool_parts(item)
            if kind == "item.updated":
                return []
            paths = (
                tuple(text(c.get("path")) for c in objs(item.get("changes")) if isinstance(c.get("path"), str))
                if ity == "file_change"
                else ()
            )
            return [ev.ToolEnd(id=ident, name=name, arg=arg, paths=paths) if done else ev.Tool(id=ident, name=name, arg=arg, paths=paths)]
        if ity == "agent_message":
            # exec --json marks no phase: only the turn end (TurnDone) says the answer is over, so no message is final by itself
            return [ev.Msg(text=text(item.get("text")), final=False)] if done else []
        if ity == "reasoning":
            return [ev.Think(text=text(item.get("text")))] if done else []
        return [ev.Unknown(type=kind)]

    def _failure(self, text: str) -> ev.HarnessEvent:
        """codex's own reason for a failed turn or an error event; stderr then holds only transport noise."""
        if WAITING_RE.match(text):
            return ev.WaitingForNetwork(text=text)
        m = RECONNECT_RE.match(text)
        if m and int(m.group(1)) < int(m.group(2)):  # "Reconnecting... 2/5" is progress; 5/5 is the failure
            return ev.Reconnecting(n=int(m.group(1)), of=int(m.group(2)), text=text)
        return ev.HarnessError(text=text, http_status=http_status(text))

    def _note(self, raw: dict[str, Json], events: list[ev.HarnessEvent]) -> None:
        """What this line established, for the classifier and the supervisor."""
        e, kind, item = self.evidence, text(raw.get("type")), obj(raw.get("item"))
        if kind.startswith(("item.", "turn.")) and kind != "turn.failed":
            e.net_at = None  # the stream moves again: the wait for the network is over
        if kind == "item.completed" and item.get("type") in WORK_ITEMS:
            e.work = True
        for x in events:
            if isinstance(x, ev.Started):
                e.ref = x.ref
            elif isinstance(x, ev.TurnDone) and x.usage:
                e.tokens = tokens_of(x.usage)
                e.cumulative = dict(e.tokens)
                e.turns += 1
            elif isinstance(x, ev.Tokens):
                e.requests += 1
            elif isinstance(x, ev.Msg):
                e.last = x.text
            elif isinstance(x, ev.Denied):
                e.denials.append(x)
            elif isinstance(x, ev.HarnessError):
                e.error = x.text
            elif isinstance(x, (ev.Reconnecting, ev.WaitingForNetwork)):
                e.transient = x.text
                if isinstance(x, ev.WaitingForNetwork):
                    e.net_at = self.clock()

    def summary(self, rc: int | None, out: str, err: str, stop: str | None, timed_out: bool) -> Summary:
        """The answer is the file `-o` wrote, else the last agent message. Usage is per invocation beside the thread's cumulative total;
        missing resume baselines leave invocation token counts unknown."""
        e = self.evidence
        text = ""
        if self.out_file:
            p = Path(self.out_file)
            with contextlib.suppress(OSError):
                text = p.read_text(
                    encoding="utf-8", errors="replace"
                ).strip()  # lossy-ok: display: the worker's answer text, returned not hashed
                p.unlink()
        final = bool(text) or bool(e.last and (e.turns or stop == "answer"))  # the turn finished: codex writes -o only at its end
        text = text or e.last
        used = rollout.read(self.sessions or self._home(self.env) / "sessions", e.ref or "", self.began) if e.ref else None
        meta = rollout.meta(self.sessions or self._home(self.env) / "sessions", e.ref or "") if e.ref else rollout.Meta()
        transcript = self.transcript(e.ref)
        limits = (
            tuple(reading.rate_limit() for reading in quota_windows(Path(transcript)) if reading.at >= self.began) if transcript else ()
        )
        total = e.tokens or (used.tokens() if used and used.requests else None)
        res: dict[str, Json] = {
            "text": text,
            "ref": e.ref,
            "tokens": _invocation_tokens(total, used, self.began),
            "turns": e.turns or None,
            "requests": used.requests if used and used.requests else e.requests or e.turns or None,
            "usage_incomplete": not e.turns,  # no turn.completed: the request in flight when the run ended is not in the usage
            "started": bool(e.ref),
            "partial": e.work,
            "answered": final,
            "cumulative": total,
        }
        return Summary(
            text=text,
            rate_limits=e.rate_limits + limits,
            rc=rc,
            res=res,
            vendor=self.vendor_error(rc),
            stderr=err,
            work=e.work,
            stands=final and not e.error,
            tail=err or text,
            model=meta.model,
            harness_version=meta.cli_version,
            harness=self.kind,
            effort=meta.effort or e.effort,  # the rollout says what the turn really ran with
        )

    def vendor_error(self, rc: int | None) -> str:
        """The failure text the classifier reads: codex's error event, else a retry that never recovered (only when the exit was a
        failure)."""
        e = self.evidence
        return e.error or (e.transient if rc != 0 else "")

    # -- the world -------------------------------------------------------------------------------------------------------------------------
    def transcript(self, ref: str | None) -> str | None:
        """The rollout file of thread `ref`, or None."""
        if not ref:
            return None
        hits = sorted((self.sessions or self._home(self.env) / "sessions").rglob(f"*{ref}.jsonl"))
        return str(hits[0]) if hits else None

    def login_probe(self, timeout: float) -> tuple[bool | None, str]:
        """(True | False | None, why) from `codex login status`: no model call, no quota; None = could not tell."""
        try:
            exe = find(self.EXE, self.env)
        except NotFound:
            return None, f"{self.EXE} CLI not installed"
        try:
            r = stream_proc.capture([str(exe.path), "login", "status"], env=self.env, timeout=timeout)
        except OSError as e:
            return None, f"{self.EXE} login check failed: {type(e).__name__}"
        if r.timed_out:
            return None, f"{self.EXE} login check failed: timeout"
        text = r.text + r.err_text
        return r.exit == 0 and "not logged" not in text.lower(), one_line(text, 120)

    @staticmethod
    def device_login_prompt(text: str) -> tuple[str | None, str | None]:
        """(link, code) printed by `codex login --device-auth`, either None while it has not printed it yet."""
        text = strip_ansi(text)
        m, c = LOGIN_URL_RE.search(text), LOGIN_CODE_RE.search(text)
        return (m.group(0) if m else None), (c.group(0) if c else None)
