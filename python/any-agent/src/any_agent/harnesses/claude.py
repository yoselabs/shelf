import json
import re
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import override

import stream_proc
from app_dirs import tool_home
from child_env import NotFound, find

from any_agent import drops
from any_agent import events as ev
from any_agent._json import Json, container, num, obj, objs, opt_int, opt_str, text
from any_agent.access import ClaudeAccess, refuse
from any_agent.context import ContextUsage, context_input
from any_agent.harnesses.claude_acct import acct_of
from any_agent.protocol import Evidence, LaunchInputs, LaunchSpec, Quiet, Summary
from any_agent.quota import rate_limit
from any_agent.sealed import SealedDir
from any_agent.tool_call import file_paths
from any_agent.usage import count
from any_agent.watch import Limits

ARG_KEYS = (
    "file_path",
    "filePath",
    "path",
    "pattern",
    "url",
    "query",
    "description",
    "command",
)
STREAM_USAGE = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
CLAUDE_ERROR_RE = re.compile(
    r"^(API Error|Credit balance|Invalid API key|Not logged in|Please run /login|Claude (AI )?usage limit|OAuth|Failed to authenticate"
    r"|Request timed out|Error:)",
    re.IGNORECASE,
)
FORBIDDEN_FLAGS = ("--bare",)
SCRUBBED_ENV = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_SIMPLE")
LANE_ENV = (
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_CUSTOM_HEADERS",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_GATEWAY",
)
LOGIN_ENV = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR")
OFF = ("", "0", "false")
REFUSAL_EVENTS = ("model_refusal_no_fallback", "model_refusal_fallback")


def main_arg(inp: dict[str, Json]) -> str:
    return next((text(inp[k]) for k in ARG_KEYS if inp.get(k)), "")


def text_of(c: object) -> str:
    if isinstance(c, list):
        return "\n".join(text(b.get("text")) if isinstance(b, dict) else text(b) for b in c)
    return text(c)


def input_of(u: dict[str, Json]) -> int:
    return int(num(u.get("input_tokens")) + num(u.get("cache_read_input_tokens")) + num(u.get("cache_creation_input_tokens")))


def tokens_of(u: dict[str, Json] | None) -> dict[str, Json] | None:
    if not u:
        return None
    return {"in": input_of(u), "cached": num(u.get("cache_read_input_tokens")), "out": u.get("output_tokens")}


def stream_usage(requests: list[dict[str, Json]]) -> dict[str, Json]:
    return {k: sum(num(r.get(k)) for r in requests) for k in STREAM_USAGE} if requests else {}


def vendor_error(j: dict[str, Json]) -> str:
    result = j.get("result")
    res = result if isinstance(result, str) else ""
    if j.get("is_error") and res and (j.get("api_error_status") or CLAUDE_ERROR_RE.match(res.strip())):
        return res.strip()
    return ""


AUTH_MODES = ("subscription", "api_key")


def launch_env(env: Mapping[str, str], auth: str = "subscription", api_key_env: str = "ANTHROPIC_API_KEY") -> dict[str, str]:
    if auth not in AUTH_MODES:
        msg = f"claude auth is one of {', '.join(AUTH_MODES)}"
        raise ValueError(msg)
    moved = [
        k
        for k in (*LANE_ENV, *(LOGIN_ENV if auth == "api_key" else ()))
        if (env.get(k, "").strip().lower() not in OFF if k.startswith("CLAUDE_CODE_USE_") else bool(env.get(k)))
    ]
    if moved:
        msg = f"claude cannot carry competing credential or routing variables: {', '.join(moved)}"
        raise ValueError(msg)
    child = {k: v for k, v in env.items() if k not in (*SCRUBBED_ENV, *LANE_ENV, api_key_env)}
    if auth == "api_key":
        if not api_key_env or api_key_env == "CLAUDE_CODE_SIMPLE" or api_key_env in LANE_ENV:
            msg = "claude api_key_env must name a credential variable"
            raise ValueError(msg)
        if api_key_env != "ANTHROPIC_API_KEY" and env.get("ANTHROPIC_API_KEY"):
            msg = "claude cannot carry competing ANTHROPIC_API_KEY"
            raise ValueError(msg)
        if not env.get(api_key_env):
            msg = f"claude auth api_key needs {api_key_env} in the environment"
            raise ValueError(msg)
        child["ANTHROPIC_API_KEY"] = env[api_key_env]
    return child


def launch_argv(i: LaunchInputs) -> list[str]:
    tools = ["Read", "Glob", "Grep"] + (["Edit", "Write"] if i.write else []) + ["Bash"]
    access = i.access_policy if i.access_policy is not None else ClaudeAccess()
    if not isinstance(access, ClaudeAccess):
        refuse("claude", access)
    argv = [i.exe, "-p", "--output-format", "stream-json", "--verbose"]
    argv += ["--model", i.model] if i.model else []
    argv += ["--effort", i.effort] if i.effort else []
    argv += ["--max-budget-usd", str(i.budget_usd)] if i.budget_usd is not None else []
    argv += ["--resume", i.resume] if i.resume else ["--session-id", str(uuid.UUID(i.session))] if i.session else []
    argv += [
        "--append-system-prompt",
        i.system,
        "--restricted",
        "--tools",
        ",".join(tools),
        "--strict-mcp-config",
        "--permission-mode",
        str(access.permission_mode),
        "--permission-prompts",
        "none",
        "--settings",
        access.settings_json(i.read_roots, i.settings),
    ]
    argv += ["--json-schema", Path(i.schema).read_text(encoding="utf-8")] if i.schema else []
    bad = [f for f in FORBIDDEN_FLAGS if f in argv]
    if bad:
        msg = f"claude is never launched with {', '.join(bad)}"
        raise ValueError(msg)
    return argv


def sealed_argv(i: LaunchInputs) -> list[str]:
    argv = [i.exe, "-p", "--output-format", "json", "--safe-mode", "--setting-sources", "", "--tools", "", "--strict-mcp-config"]
    argv += ["--disable-slash-commands", "--no-session-persistence", "--max-turns", "1", "--system-prompt", i.system]
    argv += ["--model", i.model] if i.model else []
    argv += ["--max-budget-usd", str(i.budget_usd)] if i.budget_usd is not None else []
    bad = [f for f in FORBIDDEN_FLAGS if f in argv]
    if bad:
        msg = f"claude is never launched with {', '.join(bad)}"
        raise ValueError(msg)
    return argv


CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")


class ClaudeHarness(Quiet):
    kind = "claude"
    limits = Limits.for_harness("claude")
    secret_event: type | None = None
    EXE = "claude"

    def __init__(self, *, env: Mapping[str, str]) -> None:
        self.env = env
        self.evidence = Evidence()
        self.open: dict[str | None, tuple[bool, str, str, tuple[str, ...]]] = {}
        self.seen_usage: dict[str | None, int] = {}
        self.results = self.unparsed = 0
        self.seen_compactions: set[str] = set()
        self.context_model = ""
        self.refusal_category = ""
        self.sealed_dir: SealedDir | None = None

    @override
    def effort_levels(self, model: str) -> tuple[str, ...] | None:
        return CLAUDE_EFFORTS

    @override
    def cleanup(self) -> None:
        if self.sealed_dir is not None:
            self.sealed_dir.cleanup()
            self.sealed_dir = None

    def launch_spec(self, i: LaunchInputs) -> LaunchSpec:
        env = launch_env(i.env, i.auth, i.api_key_env)
        if i.sealed:
            self.cleanup()
            self.sealed_dir = SealedDir("claude-sealed-")
            return LaunchSpec(argv=sealed_argv(i), env=env, cwd=str(self.sealed_dir.path), stdin=i.prompt)
        argv = launch_argv(i)
        self.evidence.effort = i.effort
        self.evidence.ref = i.resume or (str(uuid.UUID(i.session)) if i.session else None)
        return LaunchSpec(argv=argv, env=env, cwd=i.cwd, stdin=i.prompt)

    def parse_line(self, line: str) -> list[ev.HarnessEvent]:
        try:
            raw = json.loads(line)
        except ValueError:
            raw = None
            self.unparsed += bool(line.strip())
        if not isinstance(raw, dict):
            return []
        kind, e = text(raw.get("type")), self.evidence
        msg = obj(raw.get("message"))
        blocks = objs(msg.get("content"))
        if kind in ("assistant", "user", "result"):
            e.work = True
        if kind == "assistant":
            return self._assistant(raw, msg, blocks)
        if kind == "user":
            return self._user(blocks)
        if kind == "result":
            return self._result(raw)
        return self._metadata(raw)

    def _metadata(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        kind, e = text(raw.get("type")), self.evidence
        if kind == "rate_limit_event":
            e.rate_limits += (rate_limit(obj(raw.get("rate_limit_info"))),)
            return []
        if kind == "system" and raw.get("subtype") == "compact_boundary":
            ident = opt_str(raw.get("uuid"))
            if ident is not None and ident in self.seen_compactions:
                return []
            if ident is not None:
                self.seen_compactions.add(ident)
            e.context = (e.context or ContextUsage()).compacted()
            return [e.context]
        if kind == "system" and raw.get("subtype") in REFUSAL_EVENTS:
            self.refusal_category = text(raw.get("api_refusal_category")) or self.refusal_category
            e.refusal = "" if raw.get("subtype") == "model_refusal_fallback" else self.refusal_category or "refusal"
        if kind == "system" and raw.get("subtype") == "init":
            e.model = text(raw.get("model")) or e.model
            e.harness_version = text(raw.get("claude_code_version")) or e.harness_version
        return [] if kind in ("system", "stream_event", "rate_limit_event") else [ev.Unknown(type=kind[:60])]

    def _assistant(self, raw: dict[str, Json], msg: dict[str, Json], blocks: list[dict[str, Json]]) -> list[ev.HarnessEvent]:
        out: list[ev.HarnessEvent] = []
        tools = any(b.get("type") == "tool_use" for b in blocks)
        done = msg.get("stop_reason") == "end_turn" and not tools
        if isinstance(msg.get("stop_reason"), str):
            self.evidence.refusal = (self.refusal_category or "refusal") if msg["stop_reason"] == "refusal" else ""
        for b in blocks:
            kind = b.get("type")
            if kind == "text" and b.get("text"):
                self.evidence.last = text(b["text"])
                out.append(ev.Msg(text=self.evidence.last, final=done))
            elif kind == "thinking" and b.get("thinking"):
                out.append(ev.Think(text=text(b["thinking"])))
            elif kind == "tool_use":
                out.append(self._tool_call(b, raw.get("cwd")))
        answered = text(msg.get("model"))
        if answered and not answered.startswith("<") and not self.evidence.model:
            self.evidence.model = answered
        u = msg.get("usage")
        if isinstance(u, dict):
            if not answered.startswith("<") and raw.get("parent_tool_use_id") is None:
                self.context_model = answered or self.context_model
                self.evidence.context = (self.evidence.context or ContextUsage(compactions=0)).observe(
                    context_input(u, "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                )
            mid = opt_str(msg.get("id"))
            if mid not in self.seen_usage:
                self.seen_usage[mid] = len(self.evidence.steps)
                self.evidence.steps.append(u)
                self.evidence.requests += 1
                cached = opt_int(u.get("cache_read_input_tokens")) or 0
                out.append(
                    ev.Tokens(
                        context=self.evidence.context,
                        in_=input_of(u),
                        cached=cached,
                        out=opt_int(u.get("output_tokens")),
                        cache_write=opt_int(u.get("cache_creation_input_tokens")),
                    )
                )
            else:
                grown = self._grown(self.seen_usage[mid], u)
                if grown:
                    out.append(ev.Tokens(context=self.evidence.context, in_=0, cached=0, out=grown, cache_write=0))
        return out

    def _grown(self, index: int, u: dict[str, Json]) -> int:
        """Keep the highest count of each kind seen for one message: later snapshots of it carry the output so far."""
        before = self.evidence.steps[index]
        self.evidence.steps[index] = {**before, **{k: max(num(before.get(k)), num(u.get(k))) for k in STREAM_USAGE if k in u}}
        return int(num(self.evidence.steps[index].get("output_tokens")) - num(before.get("output_tokens")))

    def _tool_call(self, b: dict[str, Json], cwd: object) -> ev.HarnessEvent:
        inp, ident = obj(b.get("input")), opt_str(b.get("id"))
        if b.get("name") == "Bash":
            self.open[ident] = (True, "Bash", text(inp.get("command")), ())
            return ev.Cmd(id=ident, text=text(inp.get("command")), cwd=cwd if isinstance(cwd, str) else None)
        self.open[ident] = (False, text(b.get("name")), main_arg(inp), file_paths(inp))
        return ev.Tool(id=ident, name=text(b.get("name")), arg=main_arg(inp), paths=file_paths(inp))

    def _user(self, blocks: list[dict[str, Json]]) -> list[ev.HarnessEvent]:
        out: list[ev.HarnessEvent] = []
        for b in blocks:
            ident = opt_str(b.get("tool_use_id"))
            if b.get("type") != "tool_result" or ident not in self.open:
                continue
            shell, name, arg, paths = self.open.pop(ident)
            res = None if b.get("content") is None else text_of(b.get("content"))
            out.append(
                ev.CmdEnd(id=ident, text=arg, exit=1 if b.get("is_error") else None, out=res)
                if shell
                else ev.ToolEnd(id=ident, name=name, arg=arg, out=res, paths=paths)
            )
        return out

    def _result(self, raw: dict[str, Json]) -> list[ev.HarnessEvent]:
        e = self.evidence
        self.results += 1
        if e.final is not None:
            return []
        e.final = raw
        if isinstance(raw.get("stop_reason"), str):
            e.refusal = (self.refusal_category or "refusal") if raw["stop_reason"] == "refusal" else ""
        previous_context = e.context
        models = obj(raw.get("modelUsage"))
        reported = models.get(self.context_model or e.model)
        if reported is None and not (self.context_model or e.model) and len(models) == 1:
            reported = next(iter(models.values()))
        window = count(obj(reported).get("contextWindow")) or None
        if window is not None:
            base = e.context or ContextUsage()
            e.context = base.observe(base.tokens, window)
        e.turns = int(num(raw.get("num_turns")))
        out: list[ev.HarnessEvent] = [ev.TurnDone(usage=None)]
        if e.context is not None and e.context != previous_context:
            out.append(e.context)
        for x in objs(raw.get("permission_denials")):
            d = ev.Denied(
                tool=text(x.get("tool_name")), input=obj(x.get("tool_input")), reason="the CLI's permission check refused the call"
            )
            e.denials.append(d)
            out.append(d)
        return out

    def summary(self, rc: int | None, out: str, err: str, stop: str | None, timed_out: bool) -> Summary:
        e = self.evidence
        j = e.final or {}
        by_message = not e.final and stop == "answer" and bool(e.last)
        if (e.final and not j.get("is_error")) or by_message:
            rc = 0
        result = j.get("result")
        errors = "\n".join(x for x in j.get("errors") or [] if isinstance(x, str)) if isinstance(j.get("errors"), list) else ""
        text = result if isinstance(result, str) else errors or (e.last if by_message or e.rate_limits else out.strip()[-2000:])
        budget = (errors or "error_max_budget_usd") if j.get("subtype") == "error_max_budget_usd" else ""
        reported_cost = j.get("total_cost_usd")
        cost = float(reported_cost) if isinstance(reported_cost, int | float) else None
        usage = j.get("usage")
        u = usage if isinstance(usage, dict) else stream_usage(e.steps)
        failed = rc != 0 or bool(j.get("is_error"))
        tokens = tokens_of(u)
        res: dict[str, Json] = {
            "text": text,
            "ref": j.get("session_id") or e.ref,
            "cost": cost,
            "tokens": tokens,
            "acct": acct_of(u, j.get("total_cost_usd")),
            "turns": j.get("num_turns"),
            "requests": e.requests or None,
            "usage_incomplete": not e.final or tokens is None,
            "answered": bool(e.final) and not j.get("is_error"),
            "result_records": self.results,
            "unparsed_lines": self.unparsed,
            "started": e.work,
            "partial": e.work,
        }
        return Summary(
            context=e.context,
            text=text,
            rate_limits=e.rate_limits,
            rc=(rc or 1) if failed else 0,
            res=res,
            vendor=vendor_error(j),
            stderr=err,
            work=num(j.get("num_turns")) > 1,
            check=failed or timed_out,
            warnings=["answer_done_process_alive"] if by_message else ["net_after_answer"] if e.final and drops.looks_dropped(err) else [],
            cost=cost,
            tail=text,
            data=container(j.get("structured_output")),
            facts={"http_status": j.get("api_error_status"), "budget": budget},
            model=e.model,
            harness_version=e.harness_version,
            harness=self.kind,
            effort=e.effort,
            refusal=e.refusal,
        )

    def vendor_error(self, rc: int | None) -> str:
        return vendor_error(self.evidence.final or {})

    def transcript(self, ref: str | None) -> str | None:
        if not ref:
            return None
        hits = sorted((tool_home("claude", "CLAUDE_CONFIG_DIR", env=self.env) / "projects").glob("*/" + ref + ".jsonl"))
        return str(hits[0]) if hits else None

    def login_probe(
        self,
        timeout: float,
        *,
        env: Mapping[str, str] | None = None,
        auth: str = "subscription",
        api_key_env: str = "ANTHROPIC_API_KEY",
    ) -> tuple[bool | None, str]:
        try:
            child = launch_env(self.env if env is None else env, auth, api_key_env)
        except ValueError as exc:
            return False, str(exc)
        return (True, "claude API key present") if auth == "api_key" else self._status_probe(child, timeout)

    def _status_probe(self, child: Mapping[str, str], timeout: float) -> tuple[bool | None, str]:
        try:
            exe = find(self.EXE, child)
            r = stream_proc.capture([str(exe.path), "auth", "status"], env=child, timeout=timeout)
        except NotFound:
            return None, f"{self.EXE} CLI not installed"
        except OSError as x:
            return None, f"{self.EXE} login check failed: {type(x).__name__}"
        if r.timed_out:
            return None, f"{self.EXE} login check failed: timeout"
        try:
            logged_in = json.loads(r.out).get("loggedIn")
        except (ValueError, AttributeError):
            logged_in = None
        if isinstance(logged_in, bool):
            return logged_in, "claude logged in" if logged_in else "claude not logged in"
        return None, "claude login status unverified"
