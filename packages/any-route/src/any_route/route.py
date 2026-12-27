from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from pathlib import PurePath
from typing import TYPE_CHECKING

from any_route.catalog import DEFAULT, TIER_EFFORT, TIERS, Catalog, Model

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping
    from decimal import Decimal

__all__ = ["KINDS", "License", "Pick", "Routes", "Wait", "closed", "pace", "pick", "spare", "up"]

KINDS = ("subscription", "api_key")
_PLAN_WINDOWS = ("five_hour", "seven_day", "primary", "secondary")
_WHOLE = ("credit_exhausted", "usage_credits", "spent_usd")
_CLOSING = ("window_exhausted", *_WHOLE)
_WEEK_MINUTES = 10080
_SPARE_FROM, _SPARE_BEHIND = 0.75, 25
_STALE_S, _FULL, _HEALTHY_UNDER = 300, 100, 80
_LONGEST_RESET_S = 8 * 86400
_ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]*")


@dataclass(frozen=True, slots=True)
class License:
    name: str
    provider: str
    kind: str = "subscription"
    key_env: str = ""
    login_dir: str = ""
    credits: bool = False
    only: tuple[str, ...] = ()
    parallel: int | None = None
    budget_usd: Decimal | None = None
    period_days: int | None = None
    exe: str = ""
    sandbox: str = ""

    def __post_init__(self) -> None:
        problem = (
            "name must not be empty or contain '/'"
            if not self.name or "/" in self.name
            else f"kind must be one of {', '.join(KINDS)}"
            if self.kind not in KINDS
            else "an api_key license names its key_env"
            if self.kind == "api_key" and not self.key_env
            else "key_env must be the NAME of an environment variable (A-Z, 0-9, _), never a value"
            if self.key_env and not _ENV_NAME.fullmatch(self.key_env)
            else "login_dir must be an absolute path with no '..' part and no '~', on a subscription license"
            if self.login_dir and (self.kind != "subscription" or not _plain_absolute(self.login_dir))
            else "exe must be a bare program name: no path, no leading '-'"
            if self.exe and not _bare_program(self.exe)
            else "only an api_key license takes a budget"
            if self.kind != "api_key" and (self.budget_usd is not None or self.period_days is not None)
            else "parallel must be 1 or more"
            if self.parallel is not None and self.parallel < 1
            else ""
        )
        if problem:
            message = f"license {self.name!r}: {problem}"
            raise ValueError(message)


@dataclass(frozen=True, slots=True)
class Routes:
    licenses: tuple[License, ...]
    catalog: Catalog = DEFAULT
    wait_under_s: int = 900
    max_wait_s: int = 6 * 3600
    retry_unknown_s: int = 1800
    step_down: bool = False
    roles: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        names = [lic.name for lic in self.licenses]
        if len(set(names)) != len(names):
            message = "license names must be unique"
            raise ValueError(message)
        offered = {m.alias: m.provider for m in self.catalog.models}
        for lic in self.licenses:
            for alias in lic.only:
                if offered.get(alias) != lic.provider:
                    message = f"license {lic.name!r}: {alias} is not a {lic.provider} model"
                    raise ValueError(message)

        wrong = [f"{role}={tier}" for role, tier in self.roles.items() if not role or tier not in TIERS]
        if wrong:
            message = f"a role names a tier, one of {', '.join(TIERS)}: {', '.join(wrong)}"
            raise ValueError(message)

    def tier_for(self, role: str, default: str = "mid") -> str:
        tier = self.roles.get(role, default)
        if tier not in TIERS:
            message = f"unknown tier {tier!r}; one of {', '.join(TIERS)}"
            raise ValueError(message)
        return tier

    def where(self, ready: Callable[[License, Model], bool]) -> Routes:
        kept: list[License] = []
        for lic in self.licenses:
            mine = [m for m in self.catalog.models if m.provider == lic.provider and (not lic.only or m.alias in lic.only)]
            able = tuple(m.alias for m in mine if ready(lic, m))
            if able:
                kept.append(lic if len(able) == len(mine) else replace(lic, only=able))
        return replace(self, licenses=tuple(kept))


def _plain_absolute(folder: str) -> bool:
    return "\x00" not in folder and "~" not in folder and PurePath(folder).is_absolute() and ".." not in re.split(r"[/\\]", folder)


def _bare_program(exe: str) -> bool:
    return exe not in {".", ".."} and not exe.startswith("-") and exe.isprintable() and not re.search(r"[/\\\s]", exe)


@dataclass(frozen=True, slots=True)
class Pick:
    license: License
    model: Model
    effort: str
    tier: str
    why: str


@dataclass(frozen=True, slots=True)
class Wait:
    until: float
    why: str


def up(tier: str) -> str:
    return TIERS[max(0, TIERS.index(tier) - 1)]


def spare(used_percent: float, window_minutes: int, resets_at: float | None, now: float) -> bool:
    if resets_at is None or window_minutes < _WEEK_MINUTES:
        return False
    elapsed = 1 - (resets_at - now) / (window_minutes * 60)
    return _SPARE_FROM <= elapsed <= 1 and used_percent <= elapsed * _FULL - _SPARE_BEHIND


def pace(used_percent: float, window_minutes: int, resets_at: float | None, at: float, now: float) -> str:
    if resets_at is None or not all(math.isfinite(v) for v in (used_percent, window_minutes, resets_at, at, now)):
        return "unknown"
    elapsed = at - (resets_at - window_minutes * 60)
    if not 0 <= used_percent <= _FULL or window_minutes <= 0 or resets_at <= now or at > now or elapsed < 0:
        return "unknown"
    if now - at >= _STALE_S:
        return "stale"
    if used_percent == _FULL:
        return "exhausted now"
    if elapsed < max(600, window_minutes * 3):
        return "gathering pace"
    projected = used_percent / (elapsed / (window_minutes * 60))
    return "healthy" if projected < _HEALTHY_UNDER else "watch" if projected <= _FULL else "will-run-out"


def closed(rows: Iterable[Mapping[str, object]], now: float, retry_unknown_s: int = 1800) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in rows:
        name, model = str(row.get("license", "")), str(row.get("model", ""))
        cause = row.get("exhaustion")
        if cause in _CLOSING:
            whole = cause in _WHOLE or row.get("window") in _PLAN_WINDOWS
            resets, at, seconds = _number(row.get("resets_at")), _number(row.get("at")), _number(row.get("seconds"))
            ended = (now if at is None else min(at, now)) + max(seconds or 0.0, 0.0)
            stale = resets is None or resets <= ended
            out[name if whole else f"{name}/{model}"] = ended + retry_unknown_s if stale else min(resets, ended + _LONGEST_RESET_S)
        elif row.get("state") == "done":
            out.pop(f"{name}/{model}", None)
            out.pop(name, None)
    return {key: until for key, until in out.items() if until > now}


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def pick(
    routes: Routes,
    tier: str,
    closed: Mapping[str, float],
    now: float,
    *,
    spare_on: Collection[str] = (),
) -> Pick | Wait:
    if tier not in TIERS:
        message = f"unknown tier {tier!r}; one of {', '.join(TIERS)}"
        raise ValueError(message)
    soonest = 0.0
    for want in TIERS[TIERS.index(tier) :] if routes.step_down else (tier,):
        offers = _offers(routes, want, spare_on if want == tier else ())
        if not offers:
            continue
        until = [max(closed.get(lic.name, 0.0), closed.get(f"{lic.name}/{model.alias}", 0.0)) for lic, model, _ in offers]
        until = [u if u > now else 0.0 for u in until]
        first = offers[0][0]
        if want == tier and 0 < until[0] - now <= routes.wait_under_s:
            return Wait(until[0], f"{first.name} reopens soon; waiting keeps its prompt cache")
        for (lic, model, ran_as), shut in zip(offers, until, strict=True):
            if not shut:
                why = "first choice" if (lic, model) == offers[0][:2] else f"{first.name}/{offers[0][1].alias} is closed"
                if ran_as != tier:
                    why += f"; tier {tier} ran as {ran_as} ({'spare weekly quota' if want == tier else 'the wait was too long'})"
                return Pick(lic, model, TIER_EFFORT[ran_as], ran_as, why)
        nearest = min(until)
        soonest = min(soonest, nearest) if soonest else nearest
        if nearest - now <= routes.max_wait_s:
            break
    if not soonest:
        message = f"no license offers tier {tier!r}"
        raise ValueError(message)
    return Wait(soonest, f"every choice for tier {tier} is closed")


def _offers(routes: Routes, tier: str, spare_on: Collection[str]) -> list[tuple[License, Model, str]]:
    passes = [("high", [lic for lic in routes.licenses if lic.name in spare_on])] if tier == "mid" and spare_on else []
    passes.append((tier, list(routes.licenses)))
    return [
        (lic, model, ran_as)
        for ran_as, licenses in passes
        for model in routes.catalog.tier(ran_as)
        for lic in licenses
        if lic.provider == model.provider and (not lic.only or model.alias in lic.only)
    ]
