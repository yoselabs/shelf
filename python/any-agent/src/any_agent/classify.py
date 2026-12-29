import re
from collections.abc import Callable, Mapping
from functools import cache
from typing import Literal, NamedTuple

from any_agent import bad_request, drops, vendors
from any_agent._json import Json
from any_agent.quota import CREDIT_REACHED, RateLimit
from any_agent.version import harness_version

type Exhaustion = Literal["window_exhausted", "credit_exhausted", "none"]


@cache
def _ladder_words(vendor_names: tuple[str, ...]) -> vendors.Words:
    w = vendors.words(vendor_names)
    bad = re.compile(w.bad_request.pattern + "|" + "|".join((*bad_request.CODEX, *bad_request.CLAUDE)), re.IGNORECASE)
    return vendors.Words(limit=w.limit, credit=w.credit, spend=w.spend, login=w.login, network=w.network, bad_request=bad)


NET_AMBIGUOUS = ("worker_failed", "vendor_blip", "hung")


CALLER_FACTS = (("setup_failed", "setup"), ("crashed", "crash"), ("signal", "killed"), ("free_model_gone", "rate_limited"))


class Outcome(NamedTuple):
    reason: str
    detail: str
    source: str
    exhaustion: Exhaustion = "none"


class UnsupportedModel(NamedTuple):
    reason: Literal["model_unsupported"]
    detail: str
    source: str
    harness: str
    upgrade: str | None
    exhaustion: Exhaustion = "none"


def _unsupported(text: str, src: str, harness: str) -> UnsupportedModel | None:
    patterns = {
        "codex": r"model_not_found|The ['\"][^'\"\n]+['\"] model is not supported when using Codex",
        "claude": r"model_not_found|There's an issue with the selected model|invalid model name",
        "opencode": r"ProviderModelNotFoundError|model_not_found|Model not found:",
        "pi": r"model_not_found|Unknown model:|Model .* not found",
    }
    pattern = patterns.get(harness)
    if not pattern or not re.search(pattern, text, re.IGNORECASE):
        return None
    version = harness_version(harness, None, None)
    advice = f"model unsupported: upgrade {harness} ({version.upgrade})"
    if version.pinned:
        advice += f"; pinned by any-agent {version.pinned}; a newer {harness} fails readiness"
    return UnsupportedModel("model_unsupported", f"{advice}\n{text}", src, harness, version.upgrade)


HARNESS_LOGIN = {"pi": r"No API key found for \S+"}


def _login(text: str, harness: str, w: vendors.Words) -> bool:
    own = HARNESS_LOGIN.get(harness)
    return bool(w.login.search(text) or (own and re.search(own, text, re.IGNORECASE)))


def _ours(s: Mapping[str, Json], timed_out: bool, w: vendors.Words) -> Outcome | None:
    if s.get("secret"):
        return Outcome("secrets", str(s["secret"]), "ours")
    for fact, reason in CALLER_FACTS:
        if s.get(fact):
            return Outcome(reason, str(s[fact]), "ours")
    if s.get("watchdog") == "limit":
        msg = str(s.get("msg") or "")
        return Outcome("credit_exhausted" if w.credit.search(msg) else "rate_limited", msg, "ours")
    marked = {"credit": "credit_exhausted", "logged_out": "logged_out"}.get(str(s.get("watchdog")))
    if marked:
        return Outcome(marked, str(s.get("msg") or ""), "ours")
    if s.get("watchdog") == "hung":
        return Outcome("network" if s.get("net_up") is False else "hung", str(s.get("msg") or ""), "ours")
    return Outcome("timeout", "", "ours") if timed_out else None


def _by_status(http: Json, text: str, src: str) -> Outcome | None:
    if not isinstance(http, int) or not 400 <= http < 500:
        return None
    if http == 429:
        return Outcome("rate_limited", text, src)
    if http in (401, 403):
        return Outcome("logged_out", text, src)
    return Outcome("bad_request", text, src)


def _by_text(text: str, src: str, work_seen: bool, w: vendors.Words, harness: str) -> Outcome | None:
    if w.credit.search(text):
        return Outcome("credit_exhausted", text, src)
    if w.limit.search(text):
        return Outcome("rate_limited", text, src)
    if _login(text, harness, w):
        return Outcome("logged_out", text, src)
    if w.bad_request.search(text):
        return Outcome("bad_request", text, src)
    if w.network.search(text) and not work_seen:
        return Outcome("network", text, src)
    return None


def _refused(category: str, text: str, src: str, w: vendors.Words, harness: str) -> Outcome:
    if w.credit.search(text):
        return Outcome("credit_exhausted", text, src)
    if w.limit.search(text):
        return Outcome("rate_limited", text, src)
    if _login(text, harness, w):
        return Outcome("logged_out", text, src)
    return Outcome("refused", category, "harness")


def _by_exit(rc: int, vendor_event: str, stderr: str | None, work_seen: bool) -> Outcome | None:
    if rc < 0 and not vendor_event:
        return Outcome("killed", f"signal {-rc}", "exit")
    if vendor_event:
        return Outcome("worker_failed" if work_seen else "vendor_blip", vendor_event, "event")
    if rc != 0:
        tail = (stderr or "").strip()
        return Outcome("worker_failed", tail, "stderr" if tail else "exit")
    return None


def _classify_reason(
    rc: int | None,
    vendor_err: str | None,
    stderr: str | None,
    timed_out: bool,
    work_seen: bool,
    structured: Mapping[str, Json] | None,
    only: tuple[str, ...],
    *,
    harness: str,
) -> Outcome | UnsupportedModel | None:
    s = structured or {}
    vendor_event, code = (vendor_err or "").strip(), rc or 0
    w = _ladder_words(tuple(sorted(only)))
    ours = _ours(s, timed_out, w)
    if ours:
        return ours
    if s.get("budget"):
        return Outcome("budget", str(s["budget"]), "harness")
    text = vendor_event + ("\n" + (stderr or "") if code != 0 else "")
    src = "event" if vendor_event else "stderr"
    status = s.get("http_status")
    if status in (401, 403, 429):
        return _by_status(status, text, src)
    if s.get("refusal"):
        return _refused(str(s["refusal"]), text, src, w, harness)
    unsupported = None if w.credit.search(text) or w.limit.search(text) or _login(text, harness, w) else _unsupported(text, src, harness)
    return (
        unsupported
        or _by_status(status, text, src)
        or _by_text(text, src, work_seen, w, harness)
        or _by_exit(code, vendor_event, stderr, work_seen)
    )


def classify(
    rc: int | None,
    vendor_err: str | None = "",
    stderr: str | None = "",
    timed_out: bool = False,
    work_seen: bool = False,
    structured: Mapping[str, Json] | None = None,
    only: tuple[str, ...] = (),
    *,
    harness: str = "",
    rate_limits: tuple[RateLimit, ...] = (),
) -> Outcome | UnsupportedModel | None:
    result = _classify_reason(rc, vendor_err, stderr, timed_out, work_seen, structured, only, harness=harness)
    if result is None:
        return None
    words = _ladder_words(tuple(sorted(only)))
    text = (vendor_err or "") + ("\n" + (stderr or "") if rc else "")
    if result.source == "ours":
        text = result.detail if result.reason == "credit_exhausted" else ""
    exhaustion: Exhaustion = "none"
    if words.credit.search(text):
        exhaustion = "credit_exhausted"
    elif any(limit.status in CREDIT_REACHED for limit in rate_limits):
        exhaustion = "credit_exhausted"
        if result.reason == "rate_limited":
            return result._replace(reason="credit_exhausted", exhaustion=exhaustion)
    elif any(limit.exhausted for limit in rate_limits):
        exhaustion = "window_exhausted"
    return result._replace(exhaustion=exhaustion)


def with_network(o: Outcome | UnsupportedModel, net_up: Callable[[], bool]) -> Outcome | UnsupportedModel:
    if o.reason in NET_AMBIGUOUS and (drops.looks_dropped(o.detail) or not net_up()):
        return Outcome("network", o.detail, o.source, o.exhaustion)
    return o


def network_stop(evidence: str) -> Outcome:
    return Outcome("network", evidence, "event")


def says_login(text: str, only: tuple[str, ...] = ()) -> bool:
    return bool(_ladder_words(tuple(sorted(only))).login.search(text))


def says_spend(text: str, only: tuple[str, ...] = ()) -> bool:
    return bool(_ladder_words(tuple(sorted(only))).spend.search(text))


def limit_words(text: str, top: str | None) -> str:
    if re.search(r"free usage", text, re.IGNORECASE):
        return "free usage limit reached"
    for pat, word in ((r"week|7.?day", "weekly"), (r"5.?hour|five.?hour", "5-hour"), (r"daily|per day|\bday\b", "daily")):
        if re.search(pat, text, re.IGNORECASE):
            return f"{word} limit hit"
    return f"{top} limit hit" if top else "usage limit hit"
