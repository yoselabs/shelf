from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from types import ModuleType

__all__ = ["Drift", "check_surface", "surface_of"]


@dataclass(frozen=True)
class Drift:
    name: str
    declared: str | None
    live: str | None


def _describe(obj: object) -> str:
    return str(inspect.signature(obj)) if callable(obj) else f"<{type(obj).__name__}>"


def _own_methods(cls: type) -> dict[str, object]:
    found: dict[str, object] = {}
    for name, raw in vars(cls).items():
        member = getattr(raw, "__func__", raw)
        if not name.startswith("_") and inspect.isfunction(member):
            found[name] = member
    return found


def surface_of(*modules: ModuleType) -> dict[str, str]:
    out: dict[str, str] = {}
    for module in modules:
        for name in module.__all__:
            obj = getattr(module, name)
            out[f"{module.__name__}.{name}"] = _describe(obj)
            if isinstance(obj, type):
                for method, member in _own_methods(obj).items():
                    out[f"{module.__name__}.{name}.{method}"] = _describe(member)
    return out


def check_surface(declared: Mapping[str, str], *modules: ModuleType) -> tuple[Drift, ...]:
    live = surface_of(*modules)
    names = sorted(declared.keys() | live.keys())
    return tuple(Drift(name, declared.get(name), live.get(name)) for name in names if declared.get(name) != live.get(name))
