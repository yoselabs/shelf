"""What Codex's rollout file knows that `codex exec --json` does not say: one `token_count` record per model request, with the thread's
running total. `exec --json` only reports the whole turn at its end, so a killed or timed-out run loses its usage there and a run's
request count cannot be read from the stream. The rollout (`$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<time>-<thread id>.jsonl`) has both."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from any_agent import events as ev
from any_agent._json import Json, num, obj, opt_int
from any_agent.context import ContextUsage
from any_agent.usage import count

KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


class CodexContext:
    """Fold native Codex context records once, shared by the live stream and rollout recovery."""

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
            # A completed compaction may produce both the stored replacement and its notification, in either order.
            if self.pending and self.pending != kind:
                self.pending = ""
            else:
                self.value = (self.value or ContextUsage()).compacted()
                self.pending = str(kind)


def request_usage(raw: dict[str, Json], previous: list[int], context: ContextUsage | None) -> tuple[ev.Tokens | None, list[int]]:
    """One native token_count request, unless its running total repeats the previous report."""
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
    ), key


@dataclass(frozen=True)
class RolloutUsage:
    """`requests`: model requests in this invocation (records of a new running total at or after `since`); `total`: the thread's running
    total after the last of them (the whole thread's, resumed history included); `before`: the total when the invocation began."""

    requests: int
    total: dict[str, int | None]
    before: dict[str, int | None]
    context: ContextUsage | None = None

    def tokens(self) -> dict[str, Json]:
        """The thread's running total in the shape of `Summary.res["tokens"]` (input, cached, output, reasoning).
        `reasoning` is the reasoning share of `out`, present only when the rollout reports it."""
        t: dict[str, Json] = {
            "in": self.total["input_tokens"],
            "cached": self.total["cached_input_tokens"],
            "out": self.total["output_tokens"],
        }
        if self.total["reasoning_output_tokens"] is not None:
            t["reasoning"] = self.total["reasoning_output_tokens"]
        return t


@dataclass(frozen=True)
class Meta:
    """What the rollout says of the run itself: the model that answered (the last `turn_context`) and the CLI's own version
    (`session_meta.cli_version`); "" for either the file does not say."""

    model: str = ""
    cli_version: str = ""
    effort: str = ""  # the last `turn_context.effort`


def meta(sessions: Path, ref: str) -> Meta:
    path = find(sessions, ref)
    if path is None:
        return Meta()
    model = version = effort = ""
    try:
        with path.open(encoding="utf-8", errors="replace") as f:  # lossy-ok: parse: two strings from JSON lines, bad lines skipped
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
    return next(iter(sorted(sessions.rglob(f"*{ref}.jsonl"))), None)


def _when(raw: Json) -> float:
    try:
        return datetime.fromisoformat(str(raw)).timestamp()
    except ValueError:
        return 0.0


def read(sessions: Path, ref: str, since: float = 0.0) -> RolloutUsage | None:
    """The usage of thread `ref` from `since` (epoch seconds; 0 = the thread's start), or None when there is no readable rollout."""
    path = find(sessions, ref)
    if path is None:
        return None
    before: dict[str, int | None] = dict.fromkeys(KEYS, 0 if since == 0 else None)
    total: dict[str, int | None] = dict.fromkeys(KEYS)
    requests = 0
    context = CodexContext()
    try:
        with path.open(encoding="utf-8", errors="replace") as f:  # lossy-ok: parse: token counts from JSON lines, bad lines skipped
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
                    continue  # a rate-limit update carries no usage
                now = {k: count(running.get(k)) for k in KEYS}
                if now == total:
                    continue  # the same running total again: the same request
                if _when(obj(raw).get("timestamp")) < since:
                    before = now
                else:
                    requests += 1
                total = now
    except OSError:
        return None
    return RolloutUsage(requests=requests, total=total, before=before, context=context.value)
