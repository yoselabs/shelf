import re
from functools import cache

from any_agent._json import record


@record
class Vendor:
    name: str
    limit: tuple[str, ...] = ()
    credit: tuple[str, ...] = ()
    spend: tuple[str, ...] = ()
    login: tuple[str, ...] = ()
    network: tuple[str, ...] = ()
    bad_request: tuple[str, ...] = ()


@record
class Words:
    limit: re.Pattern[str]
    credit: re.Pattern[str]
    spend: re.Pattern[str]
    login: re.Pattern[str]
    network: re.Pattern[str]
    bad_request: re.Pattern[str]


def _join(parts: list[str]) -> re.Pattern[str]:
    return re.compile("|".join(parts) if parts else r"(?!)", re.IGNORECASE)


def registry() -> dict[str, Vendor]:
    from any_agent.vendors import anthropic, common, openai, xai  # noqa: PLC0415

    return {v.name: v for v in (common.VENDOR, anthropic.VENDOR, openai.VENDOR, xai.VENDOR)}


@cache
def _words(names: tuple[str, ...]) -> Words:
    vs = [v for n, v in registry().items() if n == "common" or not names or n in names]

    def pick(field: str) -> list[str]:
        return [p for v in vs for p in getattr(v, field)]

    return Words(
        limit=_join(pick("limit")),
        credit=_join(pick("credit")),
        spend=_join(pick("credit") + pick("spend")),
        login=_join(pick("login")),
        network=_join(pick("network")),
        bad_request=_join(pick("bad_request")),
    )


def words(names: tuple[str, ...] = ()) -> Words:
    for n in names:
        if n not in registry():
            raise KeyError(n)
    return _words(tuple(sorted(names)))
