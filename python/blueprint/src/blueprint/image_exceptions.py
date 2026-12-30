from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.approvals import local_today
from blueprint.profile import load_state

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.model_types import Override


def rule_ids(row_ids: set[str]) -> set[str]:
    rules = set()
    if "stack.compose.architecture" in row_ids:
        rules.update(f"compose.{rule}" for rule in ("privileged", "host_network", "docker_socket", "unbound_port", "healthcheck"))
    if "stack.dockerfile.architecture" in row_ids:
        rules.update(("dockerfile.final_user", "dockerfile.secrets"))
    if "stack.dockerfile.dependencies" in row_ids:
        rules.add("dockerfile.syntax_pin")
    return rules


def overrides(repo: Path) -> tuple[Override, ...]:
    today = local_today()
    return tuple(o for o in load_state(repo, today).overrides if o.problem(today) is None and o.record.unconfirmed(today) is None)


def excused(entries: tuple[Override, ...], rule: str, path: str, line: int) -> bool:
    return any(o.id == rule and o.covers(path, line, None) for o in entries)
