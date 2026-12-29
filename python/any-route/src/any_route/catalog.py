from __future__ import annotations

from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["DEFAULT", "TIERS", "TIER_EFFORT", "TRAINING_VALUES", "Catalog", "Model"]

TIERS = ("high", "mid", "low")
TIER_EFFORT = MappingProxyType({"high": "high", "mid": "medium", "low": "low"})
TRAINING_VALUES = ("no", "yes", "unknown")


@dataclass(frozen=True, slots=True)
class Model:
    alias: str
    provider: str
    id: str
    explicit: bool = False
    premium: bool = False
    note: str = ""


@dataclass(frozen=True, slots=True)
class Catalog:
    models: tuple[Model, ...]
    tiers: Mapping[str, tuple[str, ...]]
    training: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        aliases = [m.alias for m in self.models]
        if len(set(aliases)) != len(aliases) or any(a != a.casefold() or not a for a in aliases):
            message = "catalogue aliases must be unique, lower case and not empty"
            raise ValueError(message)
        _check_tiers(self.tiers, set(aliases))
        bad = [f"{p}={v}" for p, v in self.training.items() if v not in TRAINING_VALUES]
        if bad:
            message = f"training must be one of {', '.join(TRAINING_VALUES)}: {', '.join(bad)}"
            raise ValueError(message)

    def model(self, alias: str) -> Model:
        for m in self.models:
            if m.alias == alias:
                return m
        raise KeyError(alias)

    def resolve(self, selector: str, providers: Sequence[str] = ()) -> Model:
        key = selector.strip()
        for m in self.models:
            if m.alias == key.casefold():
                return m
        head, _, tail = key.partition(":")
        known = {m.provider for m in self.models} | set(providers)
        if tail and head.casefold() in known:
            return next(
                (m for m in self.models if (m.provider, m.id) == (head.casefold(), tail)), Model(tail, head.casefold(), tail, explicit=True)
            )
        for m in self.models:
            if m.id and m.id == key:
                return m
        message = f"unknown model {key!r}; use {', '.join(m.alias for m in self.models)} or provider:model-id"
        raise ValueError(message)

    def tier(self, name: str) -> tuple[Model, ...]:
        if name not in TIERS:
            message = f"unknown tier {name!r}; one of {', '.join(TIERS)}"
            raise ValueError(message)
        return tuple(m for m in map(self.model, self.tiers.get(name, ())) if not m.explicit)

    def tier_of(self, alias: str) -> str:
        return next((t for t in TIERS if alias in self.tiers.get(t, ())), "")

    def trains(self, provider: str) -> str:
        return self.training.get(provider, "unknown")

    def override(
        self,
        *,
        models: Sequence[Model] = (),
        tiers: Mapping[str, Sequence[str]] | None = None,
        training: Mapping[str, str] | None = None,
    ) -> Catalog:
        added = {m.alias: m for m in models}
        if len(added) != len(models):
            message = "catalogue aliases must be unique: a model is added twice"
            raise ValueError(message)
        kept = tuple(added.pop(m.alias, m) for m in self.models)
        return replace(
            self,
            models=(*kept, *added.values()),
            tiers={**self.tiers, **{name: tuple(aliases) for name, aliases in (tiers or {}).items()}},
            training={**self.training, **(training or {})},
        )


def _check_tiers(tiers: Mapping[str, tuple[str, ...]], aliases: set[str]) -> None:
    for name, listed in tiers.items():
        if name not in TIERS:
            message = f"unknown tier {name!r}; one of {', '.join(TIERS)}"
            raise ValueError(message)
        unknown = [a for a in listed if a not in aliases]
        if unknown:
            message = f"unknown alias in tier {name}: {', '.join(map(repr, unknown))}"
            raise ValueError(message)
        if len(set(listed)) != len(listed):
            message = f"duplicate alias in tier {name}"
            raise ValueError(message)


DEFAULT = Catalog(
    models=(
        Model("sol", "codex", "gpt-6.1-sol", premium=True),
        Model("luna", "codex", "gpt-6-luna"),
        Model("astra", "codex", "gpt-6.3-astra", premium=True),
        Model("sonnet", "claude", "claude-sonnet-5-6", premium=True),
        Model("haiku", "claude", "claude-haiku-5-5"),
        Model("opus", "claude", "claude-opus-5-6", premium=True),
        Model("fable", "claude", "fable", premium=True),
        Model("deepseek", "deepseek", "opencode/deepseek-v4.1-flash-free"),
        Model("grok", "grok", "xai/grok-4.7"),
        Model("glm", "zai", "zai-coding-plan/glm-5.3"),
        Model("opencode", "opencode", ""),
        Model("pi", "pi", "", explicit=True),
    ),
    tiers={"low": ("luna", "haiku", "deepseek", "grok", "glm"), "mid": ("sol", "sonnet"), "high": ("sol", "opus", "astra", "fable")},
    training={"pi": "no", "deepseek": "yes"},
)
