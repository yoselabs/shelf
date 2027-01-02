from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING

from blueprint import concerns, stack_descriptions
from blueprint.concerns.frameworks.framework import FRAMEWORK_DIR
from blueprint.concerns.stacks.profile_data import PROFILE_DIR, Role, StackProfile, load_profiles
from blueprint.concerns.stacks.stack import FRAMEWORK_ROLES, ROLES, is_checkpoint, purpose_fact
from blueprint.model import REGISTRY, Check
from blueprint.plugins import load_plugins, plugin_of

if TYPE_CHECKING:
    from collections.abc import Iterable

concerns.load()


@dataclass(frozen=True)
class Listed:
    id: str
    statement: str
    turned_on_by: str
    plugin: str = ""


def _turned_on_by(check: Check) -> str:
    name = check.applies.__name__
    fact = check.applies_when.rstrip(".") or ("always" if name == "<lambda>" else name)
    return f"{fact} (audit only: run with --audit)" if check.audit_only else fact


def _verdict_kind(role: Role | None) -> str:
    if role is None:
        return "untested: the profile does not cover this role"
    if role.untested:
        return f"untested: {role.untested}"
    if role.na:
        return f"na: {role.na}"
    return f"tool: {role.tool}"


def _registered() -> Iterable[Listed]:
    for check in REGISTRY:
        statement = check.statement
        if check.id in {"stack.roles", "framework.roles"}:
            statement += " (rows below, one per detected profile and role)"
        yield Listed(check.id, statement, _turned_on_by(check))


def _profile_rows(kind: str, directory: object, roles: tuple[str, ...]) -> Iterable[Listed]:
    profiles: dict[str, StackProfile] = load_profiles(directory)  # type: ignore[arg-type]
    for name, profile in profiles.items():
        fact = f"the {name} {'stack' if kind == 'stack' else 'framework'} is detected"
        yield Listed(f"{kind}.{name}.profile", f"the shelf has a profile for {name}: the tool for every role", fact)
        for role in (*roles, *(r for r in profile.roles if r not in roles)):
            if not is_checkpoint(profile, role):
                continue
            statement = f"{name} {role}: the profile's tool is set up and run by `just check`"
            spec = profile.roles.get(role)
            purpose = f"; and {purpose_fact(spec.requires)}" if spec and spec.requires else ""
            yield Listed(f"{kind}.{name}.{role}", statement, f"{fact}{purpose}; {_verdict_kind(spec)}")


def listing(prefix: str = "") -> list[Listed]:
    everything = [
        *_registered(),
        *_profile_rows("stack", PROFILE_DIR, ROLES),
        *_profile_rows("framework", FRAMEWORK_DIR, FRAMEWORK_ROLES),
        *(
            Listed(identifier, f"{job}: the part has its owed check", "a part of this stack is detected")
            for stack in stack_descriptions.descriptions()
            for job, identifier in stack.obligations.items()
        ),
    ]
    plugins = load_plugins()
    return sorted(
        (replace(c, plugin=plugin_of(c.id, plugins)) for c in everything if c.id.startswith(prefix)),
        key=lambda c: c.id,
    )


def as_json(rows: list[Listed]) -> str:
    return json.dumps([asdict(r) for r in rows], indent=2)


def as_table(rows: list[Listed]) -> str:
    header = Listed("ID", "STATEMENT", "TURNED ON BY", "PLUGIN")
    shown = [header, *rows]
    id_w = max(len(r.id) for r in shown)
    st_w = max(len(r.statement) for r in shown)
    pl_w = max(len(r.plugin) for r in shown)
    return "\n".join(f"{r.id:<{id_w}}  {r.plugin:<{pl_w}}  {r.statement:<{st_w}}  {r.turned_on_by}".rstrip() for r in shown)
