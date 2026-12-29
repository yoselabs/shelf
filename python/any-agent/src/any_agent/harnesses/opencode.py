import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import override

import stream_proc
from any_printable import one_line
from app_dirs import data_dir, tool_home
from child_env import NotFound, find

from any_agent import events as ev
from any_agent._json import Json, num, obj, opt_str, record, text
from any_agent.context import ContextUsage, context_input
from any_agent.harnesses import opencode_direct
from any_agent.harnesses import opencode_sandbox as box
from any_agent.harnesses.opencode_direct import OpenCodeDirect
from any_agent.harnesses.opencode_sandbox import Sandbox
from any_agent.protocol import Evidence, LaunchInputs, LaunchSpec, Quiet, Summary
from any_agent.quota import stated_limit
from any_agent.tool_call import file_paths
from any_agent.watch import Limits

FINAL_REASONS = ("stop", "end_turn", "end-turn")
REFUSAL_REASON = "content-filter"
SHELL_TOOLS = ("bash", "shell")
ARG_KEYS = ("file_path", "filePath", "path", "pattern", "url", "query", "description", "command")
PERMISSION_RE = re.compile(r'evaluated permission=(\S+) pattern=("(?:[^"\\]|\\.)*"|\S+)')
ECHO_RE = re.compile(r"\b(?:permission|pattern|input|command|args)=")
NOT_TOOLS = ("external_directory",)
ENV_OFF = {
    "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
    "OPENCODE_DISABLE_CLAUDE_CODE": "1",
    "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
    "OPENCODE_DISABLE_AUTOUPDATE": "1",
    "OPENCODE_DISABLE_SHARE": "1",
    "OPENCODE_DISABLE_LSP_DOWNLOAD": "1",
}
SESSION_VARS = ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_AUTH_JSON", "ZHIPU_API_KEY", "ZAI_API_KEY")


@record
class Profile:
    providers: tuple[str, ...] = ()
    own_data: bool = False
    price: str = "catalog"
    auth_key: str = ""
    need_key: bool = False


def opencode_step(acct: dict[str, Json] | None, tokens: dict[str, Json], cost: Json) -> dict[str, Json]:
    c = obj(tokens.get("cache"))
    a: dict[str, Json] = acct or {
        "in_fresh": 0,
        "cache_read": 0,
        "cache_write": 0,
        "out": 0,
        "cost_usd": None,
        "ttl_s": None,
        "ttl_source": "unknown",
    }
    a["in_fresh"] = num(a["in_fresh"]) + num(tokens.get("input"))
    a["cache_read"] = num(a["cache_read"]) + num(c.get("read"))
    a["cache_write"] = num(a["cache_write"]) + num(c.get("write"))
    a["out"] = num(a["out"]) + num(tokens.get("output")) + num(tokens.get("reasoning"))
    if isinstance(cost, int | float):
        a["cost_usd"] = (num(a["cost_usd"]) or 0.0) + float(cost)
    return a


def tool_text(name: str, inp: dict[str, Json]) -> str:  # noqa: ARG001
    return next((text(inp[k]) for k in ARG_KEYS if inp.get(k)), "")


def acct_close(acct: dict[str, Json] | None, price: str) -> dict[str, Json] | None:
    if not acct:
        return None
    if price == "unknown":
        acct.update(cost_usd=None, cost_source="unknown", accounting="unknown")
    elif price == "free":
        acct.update(cost_usd=0.0, cost_source="free", accounting="estimated")
    elif acct["cost_usd"] is None:
        acct.update(cost_source="unknown", accounting="unknown")
    else:
        acct.update(cost_source="harness", accounting="estimated")
    return acct


def acct_fold(steps: list[dict[str, Json]]) -> dict[str, Json] | None:
    acct: dict[str, Json] | None = None
    for st in steps:
        acct = opencode_step(acct, obj(st["tokens"]), st.get("cost"))
    return acct


class OpenCodeHarness(Quiet):
    kind = "opencode"
    limits = Limits.for_harness("opencode")
    secret_event = (ev.CmdEnd, ev.ToolEnd)

    def __init__(
        self,
        profile: Profile | None = None,
        root: Path | None = None,
        sandbox: Sandbox | None = None,
        *,
        env: Mapping[str, str],
        direct: OpenCodeDirect | None = None,
    ) -> None:
        self.env, self.direct = env, direct
        self.profile, self.root, self.sandbox = profile or Profile(), root, sandbox or Sandbox()
        self.evidence = Evidence()
        self.exe = ""
        self.shell: Path | None = None
        self.prov: list[tuple[str, str, str]] = []
        self.n = 0

    def find_exe(self) -> str:
        return str(find("opencode", self.env, [tool_home("opencode", env=self.env) / "bin"]).path)

    def supported(self) -> bool:
        if self.direct is not None:
            return True
        try:
            find("sandbox-exec", self.env, ["/usr/bin"])
        except NotFound:
            return False
        return True

    def launch_spec(self, i: LaunchInputs) -> LaunchSpec:
        if i.sealed:
            msg = "opencode has no sealed launch: its config cannot be cut off from the user's, so a pure completion is refused"
            raise ValueError(msg)
        if self.root is None:
            msg = "OpenCodeHarness needs a `root` folder to launch"
            raise ValueError(msg)
        if self.direct is not None:
            return self._direct_spec(i, self.direct, self.root)
        self.exe = i.exe
        home = self.root / "opencode-home"
        home.mkdir(parents=True, exist_ok=True)
        self.shell = self.root / f"opencode-shell-{i.session[:8]}.sh"
        env = dict(i.env, SHELL=str(self.shell), XDG_CONFIG_HOME=str(home), **ENV_OFF)
        launcher_xdg = ["XDG_CONFIG_HOME"]
        if self.profile.own_data:
            env["XDG_DATA_HOME"], env["XDG_CACHE_HOME"] = str(self.root / "opencode-free-data"), str(self.root / "opencode-free-cache")
            launcher_xdg += ["XDG_DATA_HOME", "XDG_CACHE_HOME"]
        roots = [Path(env[k]) for k in launcher_xdg]
        cache = Path(env["XDG_CACHE_HOME"]) if self.profile.own_data else self.root / "opencode-cache"
        env.update(box.cache_env(cache))
        caches = [Path(env[k]) for k in box.cache_env(cache)]
        for r in (*roots, *caches):
            r.mkdir(parents=True, exist_ok=True)
        box.write_shell(self.sandbox, i.cwd, i.write, self.shell, roots, caches, env=i.env)
        config: dict[str, Json] = {
            "permission": box.permissions(self.sandbox, i.write, i.engine_only, i.read_roots, home=box.home_of(i.env))
        }
        return self._spec(i, env, config)

    def _direct_spec(self, i: LaunchInputs, direct: OpenCodeDirect, root: Path) -> LaunchSpec:
        self.exe = i.exe
        env = dict(i.env, XDG_CONFIG_HOME=str(root / "opencode-home"), **ENV_OFF)
        opencode_direct.make_roots(env, root, own_data=self.profile.own_data)
        return self._spec(i, env, {"permission": opencode_direct.permissions(direct, self.sandbox, i)})

    def _spec(self, i: LaunchInputs, env: dict[str, str], config: dict[str, Json]) -> LaunchSpec:
        if self.profile.providers:
            for key in SESSION_VARS:
                env.pop(key, None)
            config["enabled_providers"] = list(self.profile.providers)
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config)
        argv = [
            i.exe,
            "run",
            "--pure",
            "--format",
            "json",
            "--print-logs",
            "--log-level",
            "INFO",
        ]
        argv += ["-m", i.model] if i.model else []
        argv += ["--variant", i.effort] if i.effort else []
        argv += ["--dir", i.cwd]
        argv += ["--session", i.resume] if i.resume else []
        self.evidence.effort = i.effort
        self.evidence.ref = i.resume
        return LaunchSpec(argv=argv, env=env, cwd=i.cwd, stdin=i.prompt + ("\n" + i.system if i.system else ""))

    @property
    @override
    def log_dir(self) -> Path:
        return data_dir("opencode", env=self.env) / "log"

    @override
    def echoes_input(self, line: str) -> bool:
        return bool(ECHO_RE.search(line))

    @override
    def cleanup(self) -> None:
        if self.shell:
            self.shell.unlink(missing_ok=True)

    def free_model_ok(self, model: str, env: dict[str, str]) -> bool:
        if model != "opencode/deepseek-v4.1-flash-free":
            return False
        try:
            x = stream_proc.capture([self.exe, "models", "opencode", "--verbose"], env=env, timeout=30)
            marker = model + "\n"
            if x.exit or marker not in x.text:
                return False
            entry: dict[str, Json] = json.JSONDecoder().raw_decode(x.text.split(marker, 1)[1].lstrip())[0]
            cost = obj(entry.get("cost"))
            cache = obj(cost.get("cache"))
            return (
                entry.get("providerID") == "opencode"
                and entry.get("id") == model.split("/", 1)[1]
                and entry.get("status") == "active"
                and all(
                    type(v) in (int, float) and v == 0
                    for v in (cost.get("input"), cost.get("output"), cache.get("read"), cache.get("write"))
                )
            )
        except (OSError, ValueError, TypeError, AttributeError):
            return False

    def parse_line(self, line: str) -> list[ev.HarnessEvent]:
        try:
            raw = json.loads(line)
        except ValueError:
            return []
        if not isinstance(raw, dict):
            return []
        out: list[ev.HarnessEvent] = []
        e, kind, part = self.evidence, text(raw.get("type")), obj(raw.get("part"))
        session = raw.get("sessionID")
        if session and isinstance(session, str) and not e.ref:
            e.ref = session
            out.append(ev.Started(ref=e.ref))
        if kind == "tool_use":
            out += self._tool_use(part)
        elif kind == "text" and part.get("text"):
            e.last, e.work = text(part["text"]), True
            out.append(ev.Msg(text=e.last, final=False))
        elif kind == "reasoning" and part.get("text"):
            out.append(ev.Think(text=text(part["text"])))
        elif kind == "step_finish":
            e.refusal = REFUSAL_REASON if part.get("reason") == REFUSAL_REASON else ""
            out += self._step(part)
        elif kind == "error":
            out.append(self._failed(obj(raw.get("error"))))
        elif kind not in ("step_start", "text", "reasoning"):
            out.append(ev.Unknown(type=kind[:60]))
        return out

    def _failed(self, err: dict[str, Json]) -> ev.HarnessError:
        e = self.evidence
        if err.get("type") == "provider." + REFUSAL_REASON:
            e.refusal = REFUSAL_REASON
        e.error = text(obj(err.get("data")).get("message") or err.get("message") or err.get("name") or err)
        return ev.HarnessError(text=e.error)

    def _step(self, part: dict[str, Json]) -> list[ev.HarnessEvent]:
        e, u = self.evidence, part.get("tokens")
        if not isinstance(u, dict):
            return [ev.TurnDone(usage=None)] if part.get("reason") in FINAL_REASONS else []
        c = obj(u.get("cache"))
        whole = num(u.get("input")) + num(c.get("read")) + num(c.get("write"))
        tk = e.tokens or {"in": 0, "cached": 0, "out": 0}
        e.tokens = {
            "in": num(tk["in"]) + whole,
            "cached": num(tk["cached"]) + num(c.get("read")),
            "out": num(tk["out"]) + num(u.get("output")) + num(u.get("reasoning")),
        }
        if "reasoning" in u or "reasoning" in tk:
            e.tokens["reasoning"] = num(tk.get("reasoning")) + num(u.get("reasoning"))
        e.steps.append({"tokens": u, "cost": part.get("cost")})
        e.turns += 1
        e.requests += 1
        counts = {"input": u.get("input"), "read": c.get("read", 0), "write": c.get("write", 0)}
        e.context = (e.context or ContextUsage()).observe(context_input(counts, "input", "read", "write"))
        t = ev.Tokens(
            context=e.context,
            in_=int(whole),
            cached=int(num(c.get("read"))),
            out=int(num(u.get("output")) + num(u.get("reasoning"))),
            reasoning=int(num(u.get("reasoning"))) if "reasoning" in u else None,
        )
        return [ev.TurnDone(usage=t)] if part.get("reason") in FINAL_REASONS else [t]

    def _tool_use(self, part: dict[str, Json]) -> list[ev.HarnessEvent]:
        st, inp = obj(part.get("state")), obj(obj(part.get("state")).get("input"))
        ident, name = opt_str(part.get("callID") or part.get("id")), text(part.get("tool"))
        shell, status = name.lower() in SHELL_TOOLS, st.get("status")
        self.evidence.work = True
        what = text(inp.get("command")) if shell else tool_text(name, inp)
        if status in ("pending", "running"):
            return [ev.Cmd(id=ident, text=what) if shell else ev.Tool(id=ident, name=name, arg=what, paths=file_paths(inp))]
        if status not in ("completed", "error"):
            return [ev.Unknown(type="tool_use")]
        tm, md = obj(st.get("time")), obj(st.get("metadata"))
        began, ended = tm.get("start"), tm.get("end")
        secs = (ended - began) / 1000.0 if isinstance(began, int | float) and isinstance(ended, int | float) else None
        code = md.get("exit")
        out_text = opt_str(st.get("output"))
        if out_text is None:
            out_text = opt_str(st.get("error"))
        closed = self._close_prov(name, what, shell)
        ids = closed or [(ident, what)]
        if closed:
            secs = None
        res: list[ev.HarnessEvent] = []
        for k, (i, t) in enumerate(ids):
            o = opt_str(out_text) if k == 0 else None
            res.append(
                ev.CmdEnd(
                    id=i,
                    text=what if k == 0 else t,
                    exit=code if isinstance(code, int) else 1 if status == "error" else None,
                    out=o,
                    secs=secs,
                )
                if shell
                else ev.ToolEnd(id=i, name=name, arg=what, out=o, secs=secs, paths=file_paths(inp))
            )
        res += self._denials(name, inp, text(out_text))
        return res

    def _close_prov(self, tool: str, full: str, shell: bool) -> list[tuple[str, str]]:
        rows = [r for r in self.prov if r[1] == tool]
        hit = [r for r in rows if shell and r[2] and r[2] in full] or rows[:1]
        for r in hit:
            self.prov.remove(r)
        return [(r[0], r[2]) for r in hit]

    def _denials(self, tool: str, inp: dict[str, Json], out: str) -> list[ev.HarnessEvent]:
        if "prevents you from using this specific tool call" in out:
            d = ev.Denied(tool=tool, input=inp, kind="policy", reason=one_line(out, 300))
        elif "Operation not permitted" in out and not box.network_refusal(out):
            d = ev.Denied(tool=tool, input=inp, kind="sandbox_limit", reason=one_line(out, 300))
        else:
            return []
        self.evidence.denials.append(d)
        return [d]

    @override
    def parse_log_line(self, line: str) -> list[ev.HarnessEvent]:
        m = PERMISSION_RE.search(line)
        if not m or m.group(1) in NOT_TOOLS:
            return []
        tool, pat = m.group(1), m.group(2)
        if pat.startswith('"'):
            try:
                pat = json.loads(pat)
            except ValueError:
                pat = pat.strip('"')
        self.n += 1
        ident = f"oc:{self.n}"
        self.prov.append((ident, tool, pat))
        return [ev.Cmd(id=ident, text=pat, prov=True) if tool.lower() in SHELL_TOOLS else ev.Tool(id=ident, name=tool, arg=pat, prov=True)]

    def summary(self, rc: int | None, out: str, err: str, stop: str | None, timed_out: bool) -> Summary:
        e = self.evidence
        text = e.last.strip()
        acct = acct_close(acct_fold(e.steps), self.profile.price)
        paid = (acct or {}).get("cost_usd")
        cost = float(paid) if isinstance(paid, int | float) else None
        res: dict[str, Json] = {
            "text": text,
            "ref": e.ref,
            "tokens": e.tokens,
            "turns": e.turns or None,
            "requests": e.requests or None,
            "usage_incomplete": bool(timed_out or stop or (rc or 0) < 0),
            "started": bool(e.ref),
            "partial": e.work,
            "acct": acct,
            "cost": cost,
        }
        why = e.error or (err if rc != 0 and stop != "answer" else "")
        return Summary(
            context=e.context,
            text=text,
            rc=rc,
            res=res,
            vendor=why,
            stderr="",
            work=e.work,
            stands=bool(text) and not e.error and not e.refusal,
            cost=cost,
            rate_limits=stated_limit(why),
            tail=err or text,
            model=e.model,
            harness_version=e.harness_version,
            harness=self.kind,
            effort=e.effort,
            refusal=e.refusal,
        )

    def vendor_error(self, rc: int | None) -> str:
        return self.evidence.error

    def transcript(self, ref: str | None) -> str | None:
        f = self.root / "opencode-sessions" / f"{ref}.json" if ref and self.root else None
        return str(f) if f and f.is_file() else None

    @override
    def export(self, env: dict[str, str]) -> None:
        ref = self.evidence.ref
        if not ref or self.root is None:
            return
        try:
            x = stream_proc.capture([self.exe, "export", ref], env=env, timeout=60)
            if x.exit == 0 and x.out.strip():
                f = self.root / "opencode-sessions" / f"{ref}.json"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(x.out)
                f.chmod(0o600)
        except OSError:
            pass

    def login_probe(self, timeout: float) -> tuple[bool | None, str]:
        try:
            self.find_exe()
        except NotFound:
            return None, "opencode CLI not installed"
        key = self.profile.auth_key
        if not key:
            return True, "free access needs no login"
        f = data_dir("opencode", env=self.env) / "auth.json"
        try:
            v = json.loads(f.read_text(encoding="utf-8")).get(key)
        except (OSError, ValueError, TypeError, AttributeError):
            v = None
        ok = bool(v) and (not self.profile.need_key or (isinstance(v, dict) and bool(v.get("key"))))
        return ok, f"{key} login in opencode's auth file" if ok else f"no {key} login in opencode's auth file"
