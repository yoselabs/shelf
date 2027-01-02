from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.stacks.node.design_rules.node_sources import is_config, is_test

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key

RULES = ("node-env-outside-settings",)


def scan(_repo: Path, files: Sequence[str], _all_files: Sequence[str], hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]:
    selected = set(files)
    found: dict[Key, tuple[str, ...]] = {}
    for hit in hits:
        path = PurePosixPath(hit.path)
        rule = hit.rule.removesuffix("-tsx")
        if rule not in RULES or hit.path not in selected or path.stem in {"settings", "config"}:
            continue
        if is_test(hit.path) or is_config(hit.path):
            continue
        key = rule, hit.path
        found[key] = (*found.get(key, ()), f"{hit.path}:{hit.line}: {hit.message}")
    return found
