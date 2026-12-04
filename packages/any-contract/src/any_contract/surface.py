"""A frozen public surface: the exported names and signatures a caller outside the repo relies on."""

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
    """One difference between the declared surface and the live one; ``None`` on a side means the name is absent there."""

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
    """``{qualified name: signature}`` for everything each module lists in ``__all__``.

    A class adds its constructor signature under its name and each public method it defines itself under
    ``Class.method``; a non-callable export is ``<type name>``. Signatures are ``str(inspect.signature(...))``, so
    with ``from __future__ import annotations`` they compare as written, not as resolved types.
    """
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
    """Every difference, sorted by name, between ``declared`` and the live surface of ``modules``; empty means it fits.

    A name that is only live (an addition nobody declared), only declared (a removal) or has another signature is a
    :class:`Drift`. Nothing is raised: the caller fails its test, or refuses to start, on a non-empty result.
    """
    live = surface_of(*modules)
    names = sorted(declared.keys() | live.keys())
    return tuple(Drift(name, declared.get(name), live.get(name)) for name in names if declared.get(name) != live.get(name))
