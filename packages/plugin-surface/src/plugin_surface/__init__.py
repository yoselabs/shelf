from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, NamedTuple, TypeVar

from plugin_surface._static import Described, Problem, describe_directory, describe_file

if TYPE_CHECKING:
    from collections.abc import Callable

T = TypeVar("T")

_DEFAULT_LOGGER = logging.getLogger("plugin_surface")


class Unavailable(NamedTuple):
    reason: str


@dataclass(frozen=True, slots=True)
class PluginManifest(Generic[T]):
    name: str

    protocol: type[T]

    factory: Callable[..., T | Unavailable]

    requires: tuple[str, ...] = ()

    priority: int = 0


def load_surface(
    surface_path: str,
    protocol: type[T],
    context: object,
    *,
    logger: logging.Logger | None = None,
) -> dict[str, T]:
    log = logger or _DEFAULT_LOGGER
    pkg = importlib.import_module(surface_path)
    registry: dict[str, T] = {}
    pkg_path = getattr(pkg, "__path__", None)
    if pkg_path is None:
        _try_register(pkg, protocol, context, registry, log)
        return registry

    for module_info in pkgutil.iter_modules(pkg_path, prefix=f"{surface_path}."):
        module = importlib.import_module(module_info.name)
        _try_register(module, protocol, context, registry, log)
    return registry


def _try_register(
    module: object,
    protocol: type[T],
    context: object,
    registry: dict[str, T],
    log: logging.Logger,
) -> None:
    manifest = getattr(module, "MANIFEST", None)
    if manifest is None:
        return
    if not isinstance(manifest, PluginManifest):
        log.warning(
            "plugin_manifest_wrong_type",
            extra={"fields": {"module": getattr(module, "__name__", "?"), "kind": type(manifest).__name__}},
        )
        return
    if manifest.protocol is not protocol:
        return
    instance = manifest.factory(context)
    if isinstance(instance, Unavailable):
        log.debug(
            "plugin_unavailable",
            extra={"fields": {"surface": getattr(module, "__package__", "?"), "name": manifest.name, "reason": instance.reason}},
        )
        return
    registry[manifest.name] = instance


def load_surface_sorted(
    surface_path: str,
    protocol: type[T],
    context: object,
    *,
    logger: logging.Logger | None = None,
) -> list[tuple[str, T]]:
    log = logger or _DEFAULT_LOGGER
    pkg = importlib.import_module(surface_path)
    items: list[tuple[int, str, T]] = []
    pkg_path = getattr(pkg, "__path__", None)
    modules: list[object]
    if pkg_path is None:
        modules = [pkg]
    else:
        modules = [importlib.import_module(info.name) for info in pkgutil.iter_modules(pkg_path, prefix=f"{surface_path}.")]
    for module in modules:
        manifest = getattr(module, "MANIFEST", None)
        if manifest is None or not isinstance(manifest, PluginManifest):
            continue
        if manifest.protocol is not protocol:
            continue
        instance = manifest.factory(context)
        if isinstance(instance, Unavailable):
            log.debug(
                "plugin_unavailable",
                extra={"fields": {"surface": getattr(module, "__package__", "?"), "name": manifest.name, "reason": instance.reason}},
            )
            continue
        items.append((manifest.priority, manifest.name, instance))
    items.sort(key=lambda kv: -kv[0])
    return [(name, inst) for _prio, name, inst in items]


__all__ = (
    "Described",
    "PluginManifest",
    "Problem",
    "Unavailable",
    "describe_directory",
    "describe_file",
    "load_surface",
    "load_surface_sorted",
)
