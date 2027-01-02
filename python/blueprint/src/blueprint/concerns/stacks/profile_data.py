from __future__ import annotations

import functools
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from blueprint.model import as_tables
from blueprint.toml_shape import BOOL, STR, Array, Map, Table, check

PROFILE_DIR = Path(__file__).resolve().parent.parent.parent / "profiles"
STACKS_DIR = PROFILE_DIR.parent / "stacks"

PROFILE = Table(
    {
        "stack": STR,
        "extends": STR,
        "status": STR,
        "source": STR,
        "family": STR,
        "onboard": STR,
        "runner_pin": STR,
        "runner_run": STR,
        "pins": Map(STR),
        "role": Array(
            Table(
                {
                    **dict.fromkeys(("role", "tool", "install", "gate", "untested", "na", "outcome", "requires"), STR),
                    "optional": BOOL,
                    "runs": Array(STR),
                    "installs": Array(STR),
                    "config": Array(Table()),
                    "alternative": Array(Table()),
                    "floor": Array(Table()),
                }
            )
        ),
    }
)


@dataclass(frozen=True)
class Role:
    role: str
    tool: str = ""
    install: str = ""
    config: tuple[dict[str, object], ...] = ()
    gate: str = ""
    alternatives: tuple[dict[str, object], ...] = ()
    untested: str = ""
    na: str = ""
    outcome: str = ""
    runs: tuple[str, ...] = ()
    floors: tuple[dict[str, object], ...] = ()
    installs: tuple[str, ...] = ()
    requires: str = ""
    optional: bool = False


@dataclass(frozen=True)
class StackProfile:
    stack: str
    status: str
    source: str
    roles: dict[str, Role] = field(default_factory=dict)
    family: str = ""
    pins: dict[str, str] = field(default_factory=dict)
    onboard: str = ""
    runner_pin: str = ""
    runner_run: str = ""


ALIASES = {"python": "python-uv"}


def profile_for(stack: str, profiles: dict[str, StackProfile]) -> StackProfile | None:
    return profiles.get(stack) or profiles.get(ALIASES.get(stack, ""))


def load_profiles(directory: Path = PROFILE_DIR, stacks: Path = STACKS_DIR) -> dict[str, StackProfile]:
    paths = sorted(directory.glob("*.toml"))
    if directory in {PROFILE_DIR, PROFILE_DIR / "frameworks"} or stacks != STACKS_DIR:
        relative = "frameworks" if directory.name == "frameworks" else "."
        paths.extend(sorted(stacks.glob(f"*/profiles/{relative}/*.toml")))
    files = tuple((path, path.stat().st_mtime_ns, path.stat().st_size) for path in sorted(paths))
    return dict(_profiles_at(files))


@functools.cache
def _profiles_at(files: tuple[tuple[Path, int, int], ...]) -> dict[str, StackProfile]:
    raw = [check(PROFILE, tomllib.loads(path.read_text()), path.name) for path, _, _ in files]
    by_stack = {data["stack"]: data for data in raw}
    profiles: dict[str, StackProfile] = {}
    for data in raw:
        base: dict[str, object] = by_stack[data["extends"]] if "extends" in data else {}
        mine = {r["role"]: r for r in data.get("role", [])}
        rows = [mine.pop(r["role"], r) for r in as_tables(base.get("role"))] + list(mine.values())
        roles = {
            r["role"]: Role(
                role=r["role"],
                tool=r.get("tool", ""),
                install=r.get("install", ""),
                config=tuple(r.get("config", ())),
                gate=r.get("gate", ""),
                alternatives=tuple(r.get("alternative", ())),
                untested=r.get("untested", ""),
                na=r.get("na", ""),
                outcome=r.get("outcome", ""),
                runs=tuple(r.get("runs", ())),
                floors=tuple(r.get("floor", ())),
                installs=tuple(r.get("installs", ())),
                requires=r.get("requires", ""),
                optional=bool(r.get("optional", False)),
            )
            for r in rows
        }
        profiles[data["stack"]] = StackProfile(
            data["stack"],
            data.get("status", base.get("status", "provisional")),
            data.get("source", base.get("source", "")),
            roles,
            data.get("family", base.get("family", "")),
            dict(data.get("pins", base.get("pins", {}))),
            data.get("onboard", base.get("onboard", "")),
            data.get("runner_pin", base.get("runner_pin", "")),
            data.get("runner_run", base.get("runner_run", "")),
        )
    return profiles
