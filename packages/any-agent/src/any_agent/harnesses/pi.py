from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from any_agent import events as ev
from any_agent._json import Json, num, obj, objs, opt_int, opt_str, text
from any_agent.access import PiAccess
from any_agent.context import ContextUsage, context_input
from any_agent.pin import installed_version
from any_agent.protocol import Evidence, LaunchInputs, LaunchSpec, Quiet, Summary, word
from any_agent.quota import stated_limit
from any_agent.tool_call import file_paths
from any_agent.watch import Limits

if TYPE_CHECKING:
    from collections.abc import Mapping

READ_TOOLS = "read,grep,find,ls"
WRITE_TOOLS = "read,bash,edit,write,grep,find,ls"
REFUSAL_WORDS = ("refusal", "sensitive", "content_filter", "safety", "image_safety")
TRUNCATED = "PI response truncated: final stopReason length"
QUIET_EVENTS = (
    "agent_end",
    "message_start",
    "message_update",
    "tool_execution_update",
    "compaction_start",
    "queue_update",
    "entry_appended",
    "session_info_changed",
    "thinking_level_changed",
    "summarization_retry_scheduled",
    "summarization_retry_attempt_start",
    "summarization_retry_finished",
    "bash_execution_update",
)


def content_text(value: Json) -> str | None:
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        return None
    return "\n".join(text(block.get("text")) for block in objs(value) if block.get("type") == "text")


class PiHarness(Quiet):
    kind = "pi"
    limits = Limits.for_harness("pi")
    secret_event = (ev.Cmd, ev.Tool)

    def __init__(self, *, env: Mapping[str, str]) -> None:
        self.env = dict(env)
        self.evidence = Evidence()
        self.calls: dict[str, tuple[str, dict[str, Json]]] = {}
        self.seen: set[str] = set()
        self.settled = False
        self.aborted = False
        self.cwd: str | None = None
        self.usage: ev.Tokens | None = None
        self.last_stop = ""

    def supported(self) -> bool:
        return False

    def launch_spec(self, i: LaunchInputs) -> LaunchSpec:
        if not isinstance(i.access_policy, PiAccess) or i.sandbox or i.access or i.read_roots or i.engine_only:
            msg = "PI has no built-in sandbox; constrained lanes are unsupported; explicit PiAccess is required for unsandboxed work"
            raise ValueError(msg)
        if i.sealed or i.schema or i.isolation or i.settings or i.out_file:
            msg = "PI does not support sealed launches, schema enforcement, or other harness isolation/settings/output flags"
            raise ValueError(msg)
        if not i.exe.strip() or not i.cwd.strip():
            msg = "PI executable and cwd must not be empty"
            raise ValueError(msg)
        if i.session:
            word("session", i.session)
        self.env, self.cwd = dict(i.env), i.cwd
        self.evidence = Evidence(ref=i.resume, effort=i.effort, harness_version=installed_version(i.exe, i.env) or "")
        self.calls.clear()
        self.seen.clear()
        self.settled, self.aborted, self.usage, self.last_stop = False, False, None, ""
        argv = [i.exe, "--mode", "json", "-p", "--approve" if i.access_policy.trust_project else "--no-approve"]
        argv += ["--no-extensions", "--no-mcp", "--no-skills", "--no-prompt-templates", "--no-themes"]
        argv += ["--tools", WRITE_TOOLS if i.write else READ_TOOLS]
        argv += ["--model", i.model] if i.model else []
        argv += ["--thinking", i.effort] if i.effort else []
        argv += ["--session", i.resume] if i.resume else ["--session-id", i.session] if i.session else []
        argv += ["--append-system-prompt", i.system] if i.system else []
        return LaunchSpec(argv=argv, env=i.env, cwd=i.cwd, stdin=i.prompt)

    def parse_line(self, line: str) -> list[ev.HarnessEvent]:
        try:
            raw: Json = json.loads(line)
        except ValueError:
            return []
        if not isinstance(raw, dict):
            return []
        return self._pi_events(raw)

    def _pi_events(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        kind, e = text(raw.get("type")), self.evidence
        if kind == "session" and isinstance(raw.get("id"), str):
            e.ref = text(raw["id"])
            self.cwd = opt_str(raw.get("cwd"))
            return [ev.Started(ref=e.ref)]
        if kind in ("tool_execution_start", "tool_execution_end"):
            return self._tool(raw)
        if kind == "message_end":
            return self._message(obj(raw.get("message")))
        if kind == "turn_end":
            e.turns += 1
            usage, self.usage = self.usage, None
            return [ev.TurnDone(usage=usage)]
        return self._lifecycle(raw)

    def _lifecycle(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        kind, e = text(raw.get("type")), self.evidence
        out: list[ev.HarnessEvent] = []
        if kind == "agent_settled":
            self.settled, self.aborted = True, raw.get("aborted") is True
        elif kind in ("agent_start", "turn_start"):
            self.settled = False
        elif kind == "auto_retry_start":
            self.settled = False
            e.transient, e.error = text(raw.get("errorMessage")), ""
            out = [ev.Reconnecting(n=opt_int(raw.get("attempt")) or 0, of=opt_int(raw.get("maxAttempts")) or 0, text=e.transient)]
        elif kind == "auto_retry_end":
            e.transient = ""
            out = [] if raw.get("success") else self._error(text(raw.get("finalError")) or "PI retry failed")
        elif kind in ("error", "extension_error"):
            out = self._error(text(raw.get("message") or raw.get("error")))
        elif kind == "compaction_end":
            out = self._compacted(raw)
        elif kind not in QUIET_EVENTS:
            out = [ev.Unknown(type=kind[:60])]
        return out

    def _compacted(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        e, result = self.evidence, obj(raw.get("result"))
        if raw.get("aborted") is True or not result:
            failed = text(raw.get("errorMessage"))
            return [ev.HarnessError(text=failed, kind="transient")] if failed else []
        e.context = (e.context or ContextUsage()).compacted()
        if isinstance(result.get("usage"), dict):
            e.steps.append({"usage": obj(result["usage"]), "compaction": True})
        return [e.context]

    def _error(self, message: str) -> list[ev.HarnessEvent]:
        self.evidence.error = message
        return [ev.HarnessError(text=message)]

    def _tool(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        ident = opt_str(raw.get("toolCallId"))
        name, args = text(raw.get("toolName")), obj(raw.get("args"))
        if raw.get("type") == "tool_execution_start":
            if ident:
                self.calls[ident] = (name, args)
            arg = json.dumps(args, ensure_ascii=False)
            event = (
                ev.Cmd(id=ident, text=text(args.get("command")), cwd=self.cwd)
                if name == "bash"
                else ev.Tool(id=ident, name=name, arg=arg, paths=file_paths(args))
            )
            return [event]
        name, args = self.calls.pop(ident, (name, args)) if ident else (name, args)
        result = obj(raw.get("result"))
        output = content_text(result.get("content"))
        duration = raw.get("durationMs")
        secs = float(duration) / 1000 if isinstance(duration, int | float) else None
        self.evidence.work = True
        if name != "bash":
            return [
                ev.ToolEnd(id=ident, name=name, arg=json.dumps(args, ensure_ascii=False), out=output, secs=secs, paths=file_paths(args))
            ]
        structured = obj(result.get("structuredContent"))
        if isinstance(structured.get("output"), str):
            output = text(structured["output"])
        code = opt_int(structured.get("exit_code"))
        match = re.search(r"(?:^|\n)Command exited with code (\d+)\s*$", output or "")
        if code is None and match:
            code = int(match.group(1))
        return [ev.CmdEnd(id=ident, text=text(args.get("command")), exit=code, out=output, secs=secs)]

    def _message(self, message: dict[str, Json]) -> list[ev.HarnessEvent]:
        if message.get("role") != "assistant":
            return []
        key = json.dumps(message, sort_keys=True, ensure_ascii=False)
        if key in self.seen:
            return []
        self.seen.add(key)
        e = self.evidence
        out: list[ev.HarnessEvent] = []
        if message.get("model"):
            e.model = text(message.get("provider")) + "/" + text(message["model"]) if message.get("provider") else text(message["model"])
        out.extend(
            ev.Think(text=text(block["thinking"]))
            for block in objs(message.get("content"))
            if block.get("type") == "thinking" and block.get("thinking")
        )
        answer = content_text(message.get("content"))
        e.last = answer or ""
        if answer:
            e.work = True
            out.append(ev.Msg(text=answer, final=False))
        if isinstance(message.get("usage"), dict):
            out.append(self._usage(obj(message["usage"])))
        self.last_stop = text(message.get("stopReason"))
        raw_stop = text(message.get("rawStopReason"))
        e.refusal = raw_stop if self.last_stop == "error" and raw_stop.lower() in REFUSAL_WORDS else ""
        if message.get("stopReason") in ("error", "aborted"):
            out += self._error(text(message.get("errorMessage")) or "PI assistant response aborted")
        return out

    def _usage(self, u: dict[str, Json]) -> ev.Tokens:
        e = self.evidence
        e.context = (e.context or ContextUsage()).observe(context_input(u, "input", "cacheRead", "cacheWrite"))
        whole = sum(num(u.get(k)) for k in ("input", "cacheRead", "cacheWrite")) if "input" in u else None
        t = ev.Tokens(
            context=e.context,
            in_=int(whole) if whole is not None else None,
            cached=opt_int(u.get("cacheRead")),
            out=opt_int(u.get("output")),
            cache_write=opt_int(u.get("cacheWrite")),
        )
        counts = {"in": t.in_, "cached": t.cached, "cache_write": t.cache_write, "out": t.out}
        previous = e.tokens or {}
        e.tokens = {k: num(previous.get(k)) + v if v is not None else previous.get(k) for k, v in counts.items()}
        e.steps.append({"usage": u})
        e.requests += 1
        self.usage = t
        return t

    def summary(self, rc: int | None, out: str, err: str, stop: str | None, timed_out: bool) -> Summary:
        e = self.evidence
        truncated = self.last_stop == "length"
        complete = self.settled and not self.aborted and not timed_out and not stop and rc == 0 and not e.error and not truncated
        costs = [obj(obj(step.get("usage")).get("cost")).get("total") for step in e.steps]
        known = [float(c) for c in costs if isinstance(c, int | float) and not isinstance(c, bool)]
        res: dict[str, Json] = {
            "ref": e.ref,
            "tokens": e.tokens,
            "turns": e.turns or None,
            "requests": e.requests or None,
            "started": bool(e.ref),
            "partial": e.work,
            "answered": complete and bool(e.last),
            "usage_incomplete": not complete,
            "steps": e.steps,
        }
        vendor = e.error or (err if rc != 0 and not stop else "") or (TRUNCATED if truncated else "")
        if not complete and not vendor and not stop and not timed_out:
            vendor = "PI stream did not settle successfully"
        return Summary(
            context=e.context,
            text=e.last.strip(),
            rc=rc,
            res=res,
            vendor=vendor,
            work=e.work,
            stands=complete and bool(e.last),
            tail=err or e.last,
            cost=sum(known) if known else None,
            rate_limits=stated_limit(vendor),
            model=e.model,
            harness_version=e.harness_version,
            harness=self.kind,
            effort=e.effort,
            refusal=e.refusal,
        )

    def vendor_error(self, rc: int | None) -> str:
        return self.evidence.error or (self.evidence.transient if rc else "")

    def transcript(self, ref: str | None) -> str | None:
        if not ref:
            return None
        path = Path(ref)
        if path.suffix == ".jsonl" and path.is_file():
            return str(path)
        if not re.fullmatch(r"[\w-]+", ref):
            return None
        root = self.env.get("PI_CODING_AGENT_SESSION_DIR")
        agent = self.env.get("PI_CODING_AGENT_DIR")
        home = self.env.get("HOME")
        if not root and not agent and not home:
            return None
        store = Path(root) if root else (Path(agent) if agent else Path(text(home)) / ".pi" / "agent") / "sessions"
        candidates = sorted([*store.glob(f"*_{ref}.jsonl"), *store.glob(f"*/*_{ref}.jsonl")])
        return str(candidates[0]) if len(candidates) == 1 else None

    def login_probe(self, timeout: float) -> tuple[bool | None, str]:
        return None, "Cannot tell: PI supports multiple providers; use the selected provider's readiness check and a pinned canary"
