from __future__ import annotations

import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from any_land.model import LandError

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["POLICY_PATH", "Policy", "PolicyError", "parse"]

POLICY_PATH = ".config/yose-integrate.toml"
_KEYS = {"enabled", "quick", "full", "full_interval_s", "ask", "tests"}


class PolicyError(LandError):
    pass


@dataclass(frozen=True)
class Policy:
    enabled: bool = False
    quick: tuple[str, ...] = ()
    full: tuple[str, ...] = ()
    full_interval_s: float = 1800.0
    ask: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()

    @property
    def one_tier(self) -> bool:
        return not self.quick or self.quick == self.full

    def quick_argv(self) -> tuple[str, ...]:
        return self.quick or self.full

    def holds(self, paths: Iterable[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        held: list[str] = []
        flagged: list[str] = []
        for path in paths:
            if path == POLICY_PATH:
                held.append(f"{path}: the integrate policy cannot be changed by a task")
            elif _matches(path, self.ask):
                held.append(f"{path}: asked for by the policy")
            elif _matches(path, self.tests):
                flagged.append(f"{path}: a test file changed")
        return tuple(held), tuple(flagged)

    def as_data(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "quick": list(self.quick),
            "full": list(self.full),
            "full_interval_s": self.full_interval_s,
            "ask": list(self.ask),
            "tests": list(self.tests),
        }

    @classmethod
    def from_data(cls, data: object) -> Policy:
        if not isinstance(data, dict):
            msg = "the stored policy is not an object"
            raise PolicyError(msg)
        return _build(data)


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(path, pattern) for pattern in patterns)


def _argv(raw: dict[str, object], key: str) -> tuple[str, ...]:
    value = raw.get(key, [])
    if not isinstance(value, list):
        msg = f"{key} must be a list of strings"
        raise PolicyError(msg)
    items: list[object] = list(value)
    words = tuple(item for item in items if isinstance(item, str))
    if len(words) != len(items):
        msg = f"{key} must be a list of strings"
        raise PolicyError(msg)
    return words


def _build(raw: dict[str, object]) -> Policy:
    unknown = sorted(set(raw) - _KEYS)
    if unknown:
        msg = f"unknown policy keys: {', '.join(unknown)}"
        raise PolicyError(msg)
    enabled = raw.get("enabled", False)
    interval = raw.get("full_interval_s", 1800.0)
    if not isinstance(enabled, bool):
        msg = "enabled must be true or false"
        raise PolicyError(msg)
    if isinstance(interval, bool) or not isinstance(interval, int | float) or interval < 0:
        msg = "full_interval_s must be a number of seconds, zero or more"
        raise PolicyError(msg)
    return Policy(
        enabled=enabled,
        quick=_argv(raw, "quick"),
        full=_argv(raw, "full"),
        full_interval_s=float(interval),
        ask=_argv(raw, "ask"),
        tests=_argv(raw, "tests"),
    )


def parse(text: bytes | None) -> Policy:
    if text is None:
        return Policy()
    try:
        raw = tomllib.loads(text.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        msg = f"the integrate policy does not parse: {exc}"
        raise PolicyError(msg) from exc
    return _build(raw)
