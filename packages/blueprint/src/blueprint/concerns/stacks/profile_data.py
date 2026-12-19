"""The data model of a stack or framework profile (`profiles/*.toml`) and its loader."""

from __future__ import annotations

import functools
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from blueprint.model import as_tables
from blueprint.toml_shape import BOOL, STR, Array, Map, Table, check

PROFILE_DIR = Path(__file__).resolve().parent.parent.parent / "profiles"

# The declared shape of a stack profile file: the keys `_profiles_at` reads; a key it does not name passes through. A role's `config`,
# `alternative` and `floor` rows are tables whose own keys the judging rows read, so they are held to "a table" only.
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
    """One role in a profile: the tool, how to install it, what proves it is set up and that it runs."""

    role: str
    tool: str = ""
    install: str = ""
    config: tuple[dict[str, object], ...] = ()
    gate: str = ""
    # Other ways to prove the role runs: each is a `label`, a `gate` regex over the gate text, and
    # optionally a `path`/`contains` the repo's config must also hold.
    alternatives: tuple[dict[str, object], ...] = ()
    untested: str = ""
    na: str = ""
    # An outcome contract (instead of `gate`): the role is judged by what the gate does, whatever tool does it.
    # `runs`: some step the gate reaches runs a test runner (any regex matches). `floor`: some step enforces a floor,
    # where each `floors` entry is a `label`, a `gate` regex over the gate text and optionally a `path`/`contains` the repo must hold.
    outcome: str = ""
    runs: tuple[str, ...] = ()
    floors: tuple[dict[str, object], ...] = ()
    # Where the role's executable may live, besides PATH: `$PATH`, `$DOTNET_ROOT` or an absolute folder. A
    # toolchain role names them when a second install can be the one a tool resolves (Godot's dotnet).
    installs: tuple[str, ...] = ()
    # A purpose (ADR 0026): the row applies only to a repo with this fact, `shipped-image` or `deployed`, else it is not applicable.
    requires: str = ""
    # Optional: a repo that has not set the role up is not judged (not applicable); one that has must still run it (failing otherwise).
    optional: bool = False


@dataclass(frozen=True)
class StackProfile:
    """A stack's answers, one per role."""

    stack: str
    status: str
    source: str
    roles: dict[str, Role] = field(default_factory=dict)
    # `language` (code that grows layers: needs a layering tool) or `artifact` (a file format: architecture is `na` with its reason).
    family: str = ""
    # Tools the stack runs, each with the file that says so (`uv = "uv.lock"`): blueprint.tool_pins wants them pinned in mise.toml.
    pins: dict[str, str] = field(default_factory=dict)
    # The command that writes the stack's gate (the fix of gate.one-command when there is no justfile); empty: an agent writes it.
    onboard: str = ""
    # How the stack pins `just` and how it is then run (`uv add --dev rust-just`, `run it as uv run just check`); empty: mise.toml.
    runner_pin: str = ""
    runner_run: str = ""


# A detected stack with no profile of its own that reads as another's: a Python repo without a lockfile is read as python-uv.
ALIASES = {"python": "python-uv"}


def profile_for(stack: str, profiles: dict[str, StackProfile]) -> StackProfile | None:
    """The profile that answers for a detected stack."""
    return profiles.get(stack) or profiles.get(ALIASES.get(stack, ""))


def load_profiles(directory: Path = PROFILE_DIR) -> dict[str, StackProfile]:
    """Every `<stack>.toml` in `directory`: parsed once while the files stand (an audit asks about five times), a fresh dict each call."""
    files = tuple((path, path.stat().st_mtime_ns, path.stat().st_size) for path in sorted(directory.glob("*.toml")))
    return dict(_profiles_at(files))


@functools.cache
def _profiles_at(files: tuple[tuple[Path, int, int], ...]) -> dict[str, StackProfile]:
    """The profiles of these files; the key carries each file's time and size, so an edited file is read again."""
    raw = [check(PROFILE, tomllib.loads(path.read_text()), path.name) for path, _, _ in files]  # frameworks/ is a subfolder, not read here
    by_stack = {data["stack"]: data for data in raw}
    profiles: dict[str, StackProfile] = {}
    for data in raw:
        base: dict[str, object] = by_stack[data["extends"]] if "extends" in data else {}
        # `extends = "<stack>"`: the base's roles, with this file's own `[[role]]` rows replacing the ones of the same name.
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
