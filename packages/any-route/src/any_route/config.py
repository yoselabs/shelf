from __future__ import annotations

from decimal import Decimal, InvalidOperation
from itertools import starmap
from typing import TYPE_CHECKING

from any_route.catalog import DEFAULT, Catalog, Model
from any_route.route import License, Project, Route, Routes

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["routes_from"]

_TOP = frozenset(
    {"license", "models", "tiers", "training", "roles", "wait_under_s", "max_wait_s", "retry_unknown_s", "step_down", "route", "project"}
)
_ROUTE = frozenset({"licenses", "allow_training", "step_down", "roles", "tiers"})
_PROJECT = frozenset({"root", "route"})
_MODEL = frozenset({"alias", "provider", "id", "explicit", "premium", "note"})
_LICENSE = frozenset(
    {
        "name",
        "provider",
        "kind",
        "key_env",
        "login_dir",
        "credits",
        "only",
        "parallel",
        "budget_usd",
        "period_days",
        "exe",
        "sandbox",
    }
)


def routes_from(raw: Mapping[str, object], catalog: Catalog = DEFAULT) -> Routes:
    _only(raw, _TOP, "routes")
    licenses = _tables(raw.get("license"), "routes: license")
    if not licenses:
        message = "routes: license must list one license or more"
        raise ValueError(message)
    mine = catalog.override(
        models=[_model(item) for item in _tables(raw.get("models", []), "routes: models")],
        tiers={name: _words(aliases, f"routes: tier {name}") for name, aliases in _table(raw.get("tiers", {}), "routes: tiers").items()},
        training=_word_table(raw.get("training", {}), "routes: training"),
    )
    base = Routes(licenses=tuple(_license(item) for item in licenses), catalog=mine)
    return Routes(
        licenses=base.licenses,
        catalog=mine,
        wait_under_s=_whole(raw.get("wait_under_s", base.wait_under_s), "routes: wait_under_s"),
        max_wait_s=_whole(raw.get("max_wait_s", base.max_wait_s), "routes: max_wait_s"),
        retry_unknown_s=_whole(raw.get("retry_unknown_s", base.retry_unknown_s), "routes: retry_unknown_s"),
        step_down=_flag(raw, "step_down", "routes"),
        roles=_word_table(raw.get("roles", {}), "routes: roles"),
        routes=tuple(starmap(_route, _table(raw.get("route", {}), "routes: route").items())),
        projects=tuple(_project(item) for item in _tables(raw.get("project", []), "routes: project")),
    )


def _route(name: str, value: object) -> Route:
    where = f"routes: route {name!r}"
    item = _table(value, where)
    _only(item, _ROUTE, where)
    licenses = _words(item.get("licenses"), f"{where}: licenses")
    if not licenses:
        message = f"{where}: licenses must list one license or more"
        raise ValueError(message)
    return Route(
        name=name,
        licenses=licenses,
        allow_training=_flag(item, "allow_training", where),
        step_down=_flag(item, "step_down", where) if "step_down" in item else None,
        roles=_word_table(item.get("roles", {}), f"{where}: roles"),
        tiers={
            tier: _words(aliases, f"{where}: tier {tier}") for tier, aliases in _table(item.get("tiers", {}), f"{where}: tiers").items()
        },
    )


def _project(item: dict[str, object]) -> Project:
    where = f"routes: project {item.get('root')!r}"
    _only(item, _PROJECT, where)
    return Project(root=_named(item, "root", where), route=_named(item, "route", where) if "route" in item else "")


def _model(item: dict[str, object]) -> Model:
    where = f"routes: model {item.get('alias')!r}"
    _only(item, _MODEL, where)
    return Model(
        alias=_named(item, "alias", where),
        provider=_named(item, "provider", where),
        id=_given(item, "id", where),
        explicit=_flag(item, "explicit", where),
        premium=_flag(item, "premium", where),
        note=_text(item, "note", where),
    )


def _license(item: dict[str, object]) -> License:
    where = f"routes: license {item.get('name')!r}"
    _only(item, _LICENSE, where)
    return License(
        name=_named(item, "name", where),
        provider=_named(item, "provider", where),
        kind=_text(item, "kind", where, "subscription"),
        key_env=_text(item, "key_env", where),
        login_dir=_text(item, "login_dir", where),
        credits=_flag(item, "credits", where),
        only=_words(item.get("only", []), f"{where}: only"),
        parallel=None if item.get("parallel") is None else _whole(item["parallel"], f"{where}: parallel"),
        budget_usd=_amount(item.get("budget_usd"), where),
        period_days=None if item.get("period_days") is None else _whole(item["period_days"], f"{where}: period_days"),
        exe=_text(item, "exe", where),
        sandbox=_text(item, "sandbox", where),
    )


def _only(raw: Mapping[str, object], allowed: frozenset[str], where: str) -> None:
    extra = sorted(set(raw) - allowed)
    if extra:
        message = f"{where}: unknown field {', '.join(extra)}"
        raise ValueError(message)


def _table(value: object, where: str) -> dict[str, object]:
    if isinstance(value, dict):
        entries: dict[object, object] = value
        table = {key: item for key, item in entries.items() if isinstance(key, str)}
        if len(table) == len(entries):
            return table
    message = f"{where} must be a table"
    raise ValueError(message)


def _list(value: object, where: str, of: str) -> list[object]:
    if isinstance(value, list):
        items: list[object] = value
        return items
    message = f"{where} must be a list of {of}"
    raise ValueError(message)


def _tables(value: object, where: str) -> list[dict[str, object]]:
    return [_table(item, f"{where}: each entry") for item in _list(value, where, "tables")]


def _word_table(value: object, where: str) -> dict[str, str]:
    table = _table(value, where)
    words = {key: word for key, word in table.items() if isinstance(word, str)}
    if len(words) == len(table):
        return words
    message = f"{where} must map a word to a word"
    raise ValueError(message)


def _words(value: object, where: str) -> tuple[str, ...]:
    items = _list(value, where, "aliases")
    words = tuple(word for word in items if isinstance(word, str))
    if len(words) == len(items):
        return words
    message = f"{where} must be a list of aliases"
    raise ValueError(message)


def _text(raw: Mapping[str, object], key: str, where: str, default: str = "") -> str:
    value = raw.get(key, default)
    if isinstance(value, str):
        return value
    message = f"{where}: {key} must be text"
    raise ValueError(message)


def _given(raw: Mapping[str, object], key: str, where: str) -> str:
    if key not in raw:
        message = f"{where}: {key} is required"
        raise ValueError(message)
    return _text(raw, key, where)


def _named(raw: Mapping[str, object], key: str, where: str) -> str:
    value = _given(raw, key, where)
    if not value:
        message = f"{where}: {key} must be text"
        raise ValueError(message)
    return value


def _flag(raw: Mapping[str, object], key: str, where: str) -> bool:
    value = raw.get(key, False)
    if isinstance(value, bool):
        return value
    message = f"{where}: {key} must be true or false"
    raise ValueError(message)


def _whole(value: object, where: str) -> int:
    if type(value) is int and value >= 0:
        return value
    message = f"{where} must be a whole number, 0 or more"
    raise ValueError(message)


def _amount(value: object, where: str) -> Decimal | None:
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        amount = Decimal("NaN")
    if isinstance(value, bool) or not amount.is_finite() or amount <= 0:
        message = f"{where}: budget_usd must be a positive amount"
        raise ValueError(message)
    return amount
