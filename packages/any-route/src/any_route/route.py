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

__all__ = ["KINDS", "License", "Pick", "Project", "Route", "Routes", "Wait", "closed", "pace", "pick", "pick_model", "spare", "up"]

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
class Route:
    name: str
    licenses: tuple[str, ...]
    allow_training: bool = False
    step_down: bool | None = None
    roles: Mapping[str, str] = field(default_factory=dict)
    tiers: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Project:
    root: str
    route: str = ""

    def __post_init__(self) -> None:
        if not _plain_absolute(self.root):
            message = f"project {self.root!r}: root must be an absolute path with no '..' part and no '~'"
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
    routes: tuple[Route, ...] = ()
    projects: tuple[Project, ...] = ()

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
        for route in self.routes:
            self._check(route)
        _check_projects(self.projects, {route.name for route in self.routes})

    def _check(self, route: Route) -> None:
        held = {lic.name: lic for lic in self.licenses}
        plans = [held[name].provider for name in route.licenses if name in held and held[name].kind == "subscription"]
        problem = (
            "a route has a name"
            if not route.name
            else "a route is named once"
            if sum(other.name == route.name for other in self.routes) > 1
            else f"unknown license {', '.join(sorted(set(route.licenses) - set(held)))}"
            if set(route.licenses) - set(held)
            else "a license is listed once"
            if len(set(route.licenses)) != len(route.licenses)
            else "one subscription license per provider; a second is a second account of the same plan"
            if len(set(plans)) != len(plans)
            else ""
        )
        if problem:
            message = f"route {route.name!r}: {problem}"
            raise ValueError(message)
        try:
            self._narrowed(route)
        except ValueError as error:
            message = f"route {route.name!r}: {error}"
            raise ValueError(message) from error

    def _narrowed(self, route: Route) -> Routes:
        held = {lic.name: lic for lic in self.licenses}
        return replace(
            self,
            licenses=tuple(held[name] for name in route.licenses),
            catalog=self.catalog.override(tiers=route.tiers),
            step_down=self.step_down if route.step_down is None else route.step_down,
            roles={**self.roles, **route.roles},
            routes=(),
            projects=(),
        )

    def route(self, name: str) -> Routes:
        for route in self.routes:
            if route.name == name:
                leaf = self._narrowed(route)
                return leaf if route.allow_training else _untrained(leaf)
        message = f"unknown route {name!r}; one of {', '.join(route.name for route in self.routes) or 'none'}"
        raise ValueError(message)

    def for_project(self, path: str) -> Routes:
        if not self.projects:
            return self
        here = PurePath(path)
        inside = [project for project in self.projects if here.is_relative_to(project.root)]
        if not inside:
            message = f"no project rule for {path}"
            raise ValueError(message)
        nearest = max(inside, key=lambda project: len(PurePath(project.root).parts))
        return self.route(nearest.route) if nearest.route else self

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
        names = {lic.name for lic in kept}
        routes = tuple(replace(route, licenses=tuple(name for name in route.licenses if name in names)) for route in self.routes)
        return replace(self, licenses=tuple(kept), routes=routes)


def _untrained(routes: Routes) -> Routes:
    return routes.where(lambda _lic, model: routes.catalog.trains(model.provider) == "no")


def _check_projects(projects: tuple[Project, ...], routes: set[str]) -> None:
    roots = [PurePath(project.root) for project in projects]
    if len(set(roots)) != len(roots):
        message = "project roots must be unique"
        raise ValueError(message)
    for project in projects:
        if project.route and project.route not in routes:
            message = f"project {project.root!r}: unknown route {project.route!r}"
            raise ValueError(message)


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
        until = _until(offers, closed, now)
        first = offers[0][0]
        soon = _soon(first, until[0], now, routes.wait_under_s)
        if want == tier and soon:
            return soon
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


def pick_model(routes: Routes, selector: str, closed: Mapping[str, float], now: float) -> Pick | Wait:
    model = routes.catalog.resolve(selector, providers=[lic.provider for lic in routes.licenses])
    tier = routes.catalog.tier_of(model.alias)
    offers = [(lic, model, tier) for lic in routes.licenses if lic.provider == model.provider and (not lic.only or model.alias in lic.only)]
    if not offers:
        message = f"no license can run model {model.alias!r}"
        raise ValueError(message)
    until = _until(offers, closed, now)
    first = offers[0][0]
    soon = _soon(first, until[0], now, routes.wait_under_s)
    if soon:
        return soon
    for (lic, _, _), shut in zip(offers, until, strict=True):
        if not shut:
            why = "the model was named" if lic == first else f"the model was named; {first.name} is closed"
            return Pick(lic, model, TIER_EFFORT.get(tier, ""), tier, why)
    return Wait(min(until), f"every license for {model.alias} is closed; a named model runs on no other")


def _until(offers: list[tuple[License, Model, str]], closed: Mapping[str, float], now: float) -> list[float]:
    until = [max(closed.get(lic.name, 0.0), closed.get(f"{lic.name}/{model.alias}", 0.0)) for lic, model, _ in offers]
    return [u if u > now else 0.0 for u in until]


def _soon(first: License, until: float, now: float, wait_under_s: int) -> Wait | None:
    if 0 < until - now <= wait_under_s:
        return Wait(until, f"{first.name} reopens soon; waiting keeps its prompt cache")
    return None
