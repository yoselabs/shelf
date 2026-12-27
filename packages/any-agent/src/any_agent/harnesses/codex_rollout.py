import io
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from any_agent import events as ev
from any_agent._json import Json, num, obj, opt_int
from any_agent._telemetry import opened
from any_agent.context import ContextUsage
from any_agent.quota import RateLimit, quota_windows
from any_agent.usage import count

TAIL_EVERY_S = 1.0
KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "cache_write_input_tokens")


class CodexContext:
    def __init__(self) -> None:
        self.value: ContextUsage | None = None
        self.pending: str = ""

    def feed(self, raw: dict[str, Json]) -> None:
        rec = obj(raw.get("payload")) if raw.get("type") == "event_msg" else raw
        kind = rec.get("type")
        if kind == "token_count":
            info = obj(rec.get("info"))
            last = obj(info.get("last_token_usage"))
            window = count(info.get("model_context_window")) or None
            if last or window is not None:
                base = self.value or ContextUsage(compactions=0)
                self.value = (
                    base.observe(count(last.get("input_tokens")), window)
                    if last
                    else ContextUsage(tokens=base.tokens, peak_tokens=base.peak_tokens, window_tokens=window, compactions=base.compactions)
                )
            if last:
                self.pending = ""
        elif kind in ("compacted", "context_compacted"):
            if self.pending and self.pending != kind:
                self.pending = ""
            else:
                self.value = (self.value or ContextUsage()).compacted()
                self.pending = str(kind)


def request_usage(raw: dict[str, Json], previous: list[int], context: ContextUsage | None) -> tuple[ev.Tokens | None, list[int]]:
    rec = obj(raw.get("payload")) if raw.get("type") == "event_msg" else raw
    if rec.get("type") != "token_count":
        return None, previous
    info = obj(rec.get("info"))
    total, last = obj(info.get("total_token_usage")), obj(info.get("last_token_usage"))
    key = [int(num(total.get(k))) for k in KEYS]
    if not last or key == previous:
        return None, previous
    return ev.Tokens(
        context=context,
        in_=opt_int(last.get("input_tokens")),
        cached=opt_int(last.get("cached_input_tokens")),
        out=opt_int(last.get("output_tokens")),
        reasoning=opt_int(last.get("reasoning_output_tokens")),
        cache_write=opt_int(last.get("cache_write_input_tokens")),
    ), key


@dataclass(frozen=True)
class RolloutUsage:
    requests: int
    total: dict[str, int | None]
    before: dict[str, int | None]
    context: ContextUsage | None = None

    def tokens(self) -> dict[str, Json]:
        t: dict[str, Json] = {
            "in": self.total["input_tokens"],
            "cached": self.total["cached_input_tokens"],
            "out": self.total["output_tokens"],
        }
        if self.total["reasoning_output_tokens"] is not None:
            t["reasoning"] = self.total["reasoning_output_tokens"]
        if self.total["cache_write_input_tokens"] is not None:
            t["cache_write"] = self.total["cache_write_input_tokens"]
        return t


def invocation_tokens(total: dict[str, Json] | None, used: RolloutUsage | None, since: float) -> dict[str, Json] | None:
    if total is None or since == 0:
        return total
    delta: dict[str, Json] = {}
    for key, vendor_key in zip(("in", "cached", "out", "reasoning", "cache_write"), KEYS, strict=True):
        if key == "cache_write" and key not in total:
            continue
        after = count(total.get(key))
        before = used.before[vendor_key] if used else None
        delta[key] = after - before if after is not None and before is not None and after >= before else None
    return delta


@dataclass(frozen=True)
class Meta:
    model: str = ""
    cli_version: str = ""
    effort: str = ""


def meta(sessions: Path, ref: str) -> Meta:
    path = find(sessions, ref)
    if path is None:
        return Meta()
    model = version = effort = ""
    try:
        with io.TextIOWrapper(opened(path), encoding="utf-8", errors="replace") as f:  # lossy-ok: parse
            for line in f:
                try:
                    raw = obj(json.loads(line))
                except ValueError:
                    continue
                payload = obj(raw.get("payload"))
                if raw.get("type") == "session_meta":
                    version = str(payload.get("cli_version") or version)
                elif raw.get("type") == "turn_context":
                    model = str(payload.get("model") or model)
                    effort = str(payload.get("effort") or effort)
    except OSError:
        return Meta()
    return Meta(model=model, cli_version=version, effort=effort)


def find(sessions: Path, ref: str) -> Path | None:
    if not ref:
        return None
    roots = (sessions, sessions.with_name("archived_sessions")) if sessions.name == "sessions" else (sessions,)
    names = (f"*-{ref}.jsonl", f"*-{ref}_*.jsonl", f"*-{ref}.jsonl.zst", f"*-{ref}_*.jsonl.zst")
    hits = sorted(path for root in roots for name in names for path in root.rglob(name))
    return max(hits, key=lambda path: (path.suffix != ".zst", _mtime(path)), default=None)


def limits(transcript: str | None, since: float) -> tuple[RateLimit, ...]:
    if not transcript:
        return ()
    try:
        return tuple(reading.rate_limit() for reading in quota_windows(Path(transcript)) if reading.at >= since)
    except OSError:
        return ()


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _when(raw: Json) -> float:
    try:
        return datetime.fromisoformat(str(raw)).timestamp()
    except ValueError:
        return 0.0


class Tail:
    def __init__(self, context: CodexContext) -> None:
        self.context = context
        self.path: Path | None = None
        self.offset = 0
        self.due: float | None = None

    def poll(self, sessions: Path, ref: str, now: float, since: float = 0.0) -> None:
        if not ref or (self.due is not None and now < self.due):
            return
        self.due = now + TAIL_EVERY_S
        self.path = self.path or find(sessions, ref)
        if self.path is None:
            return
        try:
            with self.path.open("rb") as f:
                f.seek(self.offset)
                new = f.read()
        except OSError:
            return
        whole = new[: new.rfind(b"\n") + 1]
        self.offset += len(whole)
        for line in whole.splitlines():
            try:
                raw = obj(json.loads(line))
            except ValueError:
                continue
            if _when(raw.get("timestamp")) >= since:
                self.context.feed(raw)


def read(sessions: Path, ref: str, since: float = 0.0) -> RolloutUsage | None:
    path = find(sessions, ref)
    if path is None:
        return None
    before: dict[str, int | None] = dict.fromkeys(KEYS, 0 if since == 0 else None)
    total: dict[str, int | None] = dict.fromkeys(KEYS)
    requests = 0
    context = CodexContext()
    try:
        with io.TextIOWrapper(opened(path), encoding="utf-8", errors="replace") as f:  # lossy-ok: parse
            for line in f:
                try:
                    raw = json.loads(line)
                except ValueError:
                    continue
                if _when(obj(raw).get("timestamp")) >= since:
                    context.feed(obj(raw))
                rec = obj(obj(raw).get("payload"))
                if rec.get("type") != "token_count":
                    continue
                running = obj(obj(rec.get("info")).get("total_token_usage"))
                if not running:
                    continue
                now = {k: count(running.get(k)) for k in KEYS}
                if now == total:
                    continue
                if _when(obj(raw).get("timestamp")) < since:
                    before = now
                else:
                    requests += 1
                total = now
    except OSError:
        return None
    return RolloutUsage(requests=requests, total=total, before=before, context=context.value)
