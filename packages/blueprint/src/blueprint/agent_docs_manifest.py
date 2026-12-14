"""The template manifest owns required and retired agent-doc subjects."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import template

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class Subjects:
    """Required templates and explicit retirements, validated together."""

    required: frozenset[str]
    retired: frozenset[str]


def read(path: Path) -> Subjects:
    """Read the template manifest or raise a named template refusal."""
    prefix = f"agent-doc templates unavailable: invalid manifest {path.name}: "
    try:
        manifest = tomllib.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, OSError) as exc:
        reason = "invalid UTF-8" if isinstance(exc, UnicodeDecodeError) else exc.strerror or type(exc).__name__
        message = f"agent-doc templates unavailable: unreadable manifest {path.name}: {reason}"
        raise ModuleNotFoundError(message) from exc
    except tomllib.TOMLDecodeError as exc:
        message = f"{prefix}invalid TOML: {exc}"
        raise ModuleNotFoundError(message) from exc
    groups = {key: _manifest_group(manifest, key, prefix) for key in ("required", "retired")}
    if groups["required"] & groups["retired"]:
        message = f"{prefix}required and retired must be disjoint"
        raise ModuleNotFoundError(message)
    template.require_templates(f"agents/{name}.md" for name in groups["required"])
    return Subjects(groups["required"], groups["retired"])


def _manifest_group(manifest: dict[str, object], key: str, prefix: str) -> frozenset[str]:
    if key not in manifest:
        message = f"{prefix}missing `{key}`"
        raise ModuleNotFoundError(message)
    items = manifest[key]
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        message = f"{prefix}`{key}` must be an array of strings"
        raise ModuleNotFoundError(message)
    group = frozenset(items)
    if len(group) != len(items):
        message = f"{prefix}`{key}` must contain unique strings"
        raise ModuleNotFoundError(message)
    return group
