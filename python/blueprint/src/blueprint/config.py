from __future__ import annotations

import copy
import tomllib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from blueprint import approval_entry, config_removed, config_step, image_entry, marker_entry
from blueprint.config_table import Table
from blueprint.config_unknown import Unknown, installed_slots, line, unused_agent_keys
from blueprint.config_waivers import WaiverEntry
from blueprint.config_waivers import read as _waivers
from blueprint.errors import BlueprintError
from blueprint.model_walk import as_list, python_folder, toml_table

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

STATE_FILE = ".config/blueprint.toml"
LEGACY_STATE_FILE = "docs/blueprint/blueprint.toml"
ROOT_STATE_FILE = "blueprint.toml"
STATE_FILES = (STATE_FILE, LEGACY_STATE_FILE, ROOT_STATE_FILE)
ENGINE_TABLES = ("gate", "test", "verify")


class ConflictError(BlueprintError, ValueError):
    pass


@dataclass(frozen=True)
class Generated:
    name: str
    command: str
    outputs: tuple[str, ...]
    reads: tuple[str, ...]
    needs: tuple[str, ...]


@dataclass(frozen=True)
class GateConfig:
    adr_index: bool = False
    release_gate: bool = False
    spell_paths: tuple[str, ...] = ()
    steps: tuple[str, ...] = ()
    image_pins: bool = False
    image_pin_contexts: tuple[str, ...] = ()
    image_pin_exempt: tuple[str, ...] = ()
    generated: tuple[Generated, ...] = ()
    preflight: tuple[str, ...] = ()
    declared: tuple[config_step.Step, ...] = ()


@dataclass(frozen=True)
class UnitConfig:
    paths: tuple[str, ...] = ()
    rest: bool = False
    reads: tuple[str, ...] = ()
    observe: bool = False


@dataclass(frozen=True)
class TestConfig:
    coverage: str = ""
    floor: float | None = None
    pytest_args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict[str, str])
    randomize: bool = False
    workers: int | None = None
    units: dict[str, UnitConfig] = field(default_factory=dict[str, UnitConfig])


@dataclass(frozen=True)
class VerifyConfig:
    pure_core: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolConfig:
    gate: GateConfig = GateConfig()
    test: TestConfig = TestConfig()
    verify: VerifyConfig = VerifyConfig()
    waivers: tuple[WaiverEntry, ...] = ()


@dataclass(frozen=True)
class OverrideEntry:
    id: str
    scope: str
    reason: str
    expires: object
    adr: str
    decided_by: str
    project: str
    code: str
    confirmed_on: object = None
    said: str = ""
    approved_claim: str = ""


@dataclass(frozen=True)
class IgnoreEntry:
    path: str
    reason: str
    expires: object
    adr: str


@dataclass(frozen=True)
class JudgementEntry:
    claim: str
    where: str
    reason: str
    decided_by: str


@dataclass(frozen=True)
class EdgeEntry:
    source: str
    target: str
    via: str
    reason: str


@dataclass(frozen=True)
class ModuleEntry:
    path: str
    stack: str
    frameworks: object
    name: str
    build: str = ""


@dataclass(frozen=True)
class SharedEntry:
    path: str
    reason: str


@dataclass(frozen=True)
class ReleaseEntry:
    artifact: str
    build: str = ""
    deny: tuple[str, ...] = ()
    allow: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValueEntry:
    name: str
    tag: str
    text: str


@dataclass(frozen=True)
class RatchetEntry:
    name: str
    command: tuple[str, ...]
    baseline: bool = field(default=False)
    until: date | None = None
    decided_by: str = ""
    confirmed_on: date | None = None


@dataclass(frozen=True)
class ProtectedEntry:
    path: str
    may: str
    stop: str


@dataclass(frozen=True)
class ProfileConfig:
    kind: str = ""
    surfaces: tuple[str, ...] = ()
    traits: tuple[str, ...] = ()
    stacks: tuple[str, ...] = ()
    tracker: str = ""
    frameworks: dict[str, str] = field(default_factory=dict[str, str])
    ignore: tuple[IgnoreEntry, ...] = ()
    classified: tuple[JudgementEntry, ...] = ()
    rejected: tuple[JudgementEntry, ...] = ()


@dataclass(frozen=True)
class SettingsConfig:
    worktree_sync_hours: float | None = None
    clean_clone_seconds: float | None = None
    beads: bool = False
    no_hooks: bool = False
    allow: tuple[str, ...] = ()


@dataclass(frozen=True)
class StateConfig:
    profile: ProfileConfig = ProfileConfig()
    overrides: tuple[OverrideEntry, ...] = ()
    settings: SettingsConfig = SettingsConfig()
    plugins: dict[str, object] = field(default_factory=dict[str, object])
    edges: tuple[EdgeEntry, ...] = ()
    agents: dict[str, str] = field(default_factory=dict[str, str])
    waivers: tuple[WaiverEntry, ...] = ()
    modules: tuple[ModuleEntry, ...] = ()
    releases: tuple[ReleaseEntry, ...] = ()
    values: tuple[ValueEntry, ...] = ()
    protected: tuple[ProtectedEntry, ...] = ()
    shared: tuple[SharedEntry, ...] = ()
    ratchets: tuple[RatchetEntry, ...] = ()
    approvals: tuple[approval_entry.ApprovalEntry, ...] = ()
    markers: tuple[marker_entry.MarkerEntry, ...] = ()
    image: image_entry.ImageEntry = field(default_factory=image_entry.ImageEntry)


def _judgements(t: Table, key: str) -> tuple[JudgementEntry, ...]:
    return tuple(JudgementEntry(j.text("claim"), j.text("where"), j.text("reason"), j.text("decided_by")) for j in t.tables(key))


def _profile(t: Table) -> ProfileConfig:
    frameworks = t.table("frameworks")
    return ProfileConfig(
        t.text("kind"),
        t.texts("surfaces"),
        t.texts("traits"),
        t.texts("stacks"),
        t.text("tracker"),
        {k: str(frameworks.raw(k)) for k in frameworks.names()},
        tuple(IgnoreEntry(i.text("path"), i.text("reason"), i.raw("expires"), i.text("adr")) for i in t.tables("ignore")),
        _judgements(t, "classified"),
        _judgements(t, "rejected"),
    )


def parse_state(data: object) -> tuple[StateConfig, list[Unknown]]:
    t = Table(data, "")
    settings = t.table("settings")
    plugins = t.table("plugins")
    agents = t.table("agents")
    _engine(t)
    state = StateConfig(
        _profile(t.table("profile")),
        tuple(
            OverrideEntry(
                o.text("id"),
                o.text("scope"),
                o.text("reason"),
                o.raw("expires"),
                o.text("adr"),
                o.text("decided_by"),
                o.text("project"),
                o.text("code"),
                o.raw("confirmed_on"),
                o.text("said"),
                o.text("approved_claim"),
            )
            for o in t.tables("override")
        ),
        SettingsConfig(
            settings.number("worktree-sync-hours"),
            settings.number("clean-clone-seconds"),
            settings.flag("beads"),
            settings.flag("no-hooks"),
            settings.texts("allow"),
        ),
        {k: plugins.raw(k) for k in plugins.names()},
        tuple(EdgeEntry(e.text("from"), e.text("to"), e.text("via"), e.text("reason")) for e in t.tables("edge")),
        {k: str(agents.raw(k)) for k in agents.names()},
        _waivers(t.table("tool").table("blueprint")),
        tuple(
            ModuleEntry(m.text("path"), m.text("stack"), m.raw("frameworks"), m.text("name"), m.text("build")) for m in t.tables("module")
        ),
        tuple(ReleaseEntry(r.text("artifact"), r.text("build"), r.texts("deny"), r.texts("allow")) for r in t.tables("release")),
        tuple(ValueEntry(v.text("name"), v.text("tag"), v.text("text")) for v in t.tables("values")),
        tuple(ProtectedEntry(f.text("path"), f.text("may"), f.text("stop")) for f in t.tables("protected")),
        tuple(SharedEntry(s.text("path"), s.text("reason")) for s in t.tables("shared")),
        tuple(
            RatchetEntry(
                r.text("name"), r.texts("command"), r.flag("baseline"), r.day("until"), r.text("decided_by"), r.day("confirmed_on")
            )
            for r in t.tables("ratchet")
        ),
        approval_entry.read(t),
        marker_entry.read(t),
        image_entry.read(t.table("image")),
    )
    return state, t.unknown()


def _gate(t: Table) -> GateConfig:
    return GateConfig(
        t.flag("adr-index"),
        t.flag("release-gate"),
        t.texts("spell-paths"),
        t.texts("steps"),
        t.flag("image-pins"),
        t.texts("image-pin-contexts"),
        t.texts("image-pin-exempt"),
        tuple(
            Generated(g.text("name"), g.text("command"), g.texts("outputs"), g.texts("reads"), g.texts("needs"))
            for g in t.tables("generated")
        ),
        t.texts("preflight"),
        config_step.gate_steps(t),
    )


def _unit(t: Table) -> UnitConfig:
    return UnitConfig(t.texts("paths"), t.flag("rest"), t.texts("reads"), t.flag("observe"))


def _test_table(t: Table) -> TestConfig:
    units = t.table("units")
    return TestConfig(
        t.text("coverage"),
        t.number("floor"),
        t.texts("pytest-args"),
        t.texts_map("env"),
        t.flag("randomize"),
        t.count("workers"),
        {name: _unit(units.table(name)) for name in units.names()},
    )


def _engine(t: Table) -> tuple[GateConfig, TestConfig, VerifyConfig]:
    verify = VerifyConfig(*map(t.table("verify").texts, ("pure-core", "platforms")))
    return _gate(t.table("gate")), _test_table(t.table("test")), verify


def parse_tool(pyproject: object) -> tuple[ToolConfig, list[Unknown]]:
    t = Table(pyproject, "").table("tool").table("blueprint")
    return ToolConfig(*_engine(t), _waivers(t)), t.unknown()


def manifest(repo: Path) -> Path:
    return repo / (python_folder(repo) or ".") / "pyproject.toml"


def _read(path: Path) -> dict[str, object] | Exception:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        return exc


def state_files(repo: Path) -> list[str]:
    return [n for n in STATE_FILES if (repo / n).is_file()]


def state_paths(repo: Path) -> list[str]:
    return [n for n in STATE_FILES if (repo / n).exists() or (repo / n).is_symlink()]


def config_escapes_repo(repo: Path) -> bool:
    parent = (repo / STATE_FILE).parent
    return parent.is_symlink() and not parent.resolve().is_relative_to(repo.resolve())


def validate_state_move(repo: Path) -> None:
    if config_escapes_repo(repo):
        msg = "state conflict: .config is a symlink resolving outside the repo; keep the state inside the repo"
        raise ValueError(msg)
    present = state_paths(repo)
    for name in present:
        path = repo / name
        if path.is_symlink():
            msg = f"state conflict: {name} is a symlink; use a regular state file in {STATE_FILE}"
            raise ValueError(msg)
        if not path.is_file():
            msg = f"state conflict: {name} is not a regular file; keep one state file in {STATE_FILE}"
            raise ValueError(msg)
    if len(present) > 1:
        msg = f"state conflict: {' and '.join(present)} both exist; keep one in {STATE_FILE}"
        raise ValueError(msg)
    if not present:
        return
    name = present[0]
    data = _read(repo / name)
    match data:
        case Exception():
            msg = f"state conflict: {name} is not valid TOML: {data}"
            raise ValueError(msg) from data


def move_state(repo: Path) -> list[str]:
    validate_state_move(repo)
    if not (present := state_files(repo)):
        return []
    name = present[0]
    if name == STATE_FILE:
        return []
    target = repo / STATE_FILE
    created = not target.parent.exists()
    target.parent.mkdir(exist_ok=True)
    try:
        (repo / name).rename(target)
    except OSError as error:
        if created:
            try:
                target.parent.rmdir()
            except OSError as leftover:
                raise error from leftover
        raise
    return [f"{name} -> {STATE_FILE}"]


def state(repo: Path) -> tuple[StateConfig, list[Unknown], str | None]:
    name = next(iter(state_files(repo)), None)
    data = _read(repo / name) if name else None
    if not isinstance(data, dict):
        return StateConfig(), [], name
    parsed, unknown = parse_state(data)
    return parsed, unknown, name


def _engine_state(repo: Path) -> tuple[Path, str, dict[str, object]] | None:
    here = repo.resolve()
    top = next((d for d in (here, *here.parents) if (d / ".git").exists()), here)
    for folder in (here, *here.parents):
        if names := state_files(folder):
            data = _read(folder / names[0])
            found = {k: data[k] for k in ENGINE_TABLES if k in data} if isinstance(data, dict) else {}
            return (folder, names[0], found) if found else None
        if folder == top:
            break
    return None


def engine_file(repo: Path) -> Path | None:
    found = _engine_state(repo)
    return found[0] / found[1] if found else None


def _merged(repo: Path, pyproject: dict[str, object]) -> dict[str, object]:
    tools = pyproject.get("tool")
    own = tools.get("blueprint") if isinstance(tools, dict) else None
    merged: dict[str, object] = {str(k): v for k, v in own.items()} if isinstance(own, dict) else {}
    if (found := _engine_state(repo)) is None:
        return merged
    root, source, tables = found
    for name, theirs in tables.items():
        mine = merged.get(name)
        if not isinstance(theirs, dict):
            continue
        mine = mine if isinstance(mine, dict) else {}
        if both := sorted(set(mine) & set(theirs)):
            here = manifest(repo).resolve()
            label = here.relative_to(root).as_posix() if here.is_relative_to(root) else str(here)
            msg = (
                f"{label} [tool.blueprint.{name}] and {source} [{name}] both set {', '.join(both)}: "
                "keep each key in one of them (the state file is its home)"
            )
            raise ConflictError(msg)
        merged[name] = {**mine, **theirs}
    return merged


def _pyproject(repo: Path) -> dict[str, object]:
    data = _read(manifest(repo))
    return data if isinstance(data, dict) else {}


def tool(repo: Path, *, pyproject: dict[str, object] | None = None) -> tuple[ToolConfig, list[Unknown]]:
    data = _pyproject(repo) if pyproject is None else pyproject
    return parse_tool({"tool": {"blueprint": _merged(repo, data)}})[0], parse_tool(data)[1]


def manifest_table(repo: Path) -> dict[str, object]:
    return toml_table(_pyproject(repo), "tool", "blueprint")


def waivers(repo: Path) -> tuple[WaiverEntry, ...]:
    return parse_tool(_pyproject(repo))[0].waivers


def without_waivers(document: dict[str, object], indices: set[int]) -> dict[str, object]:
    wanted = copy.deepcopy(document)
    table = toml_table(wanted, "tool", "blueprint")
    remaining = [entry for index, entry in enumerate(as_list(table.get("waivers"))) if index not in indices]
    if remaining:
        table["waivers"] = remaining
    else:
        table.pop("waivers", None)
    return wanted


def problems(repo: Path, *, agent_slots: set[str] | None = None) -> list[str]:
    parsed, unknown, name = state(repo)
    if name and (slots := installed_slots() if agent_slots is None else agent_slots) is not None:
        unknown += unused_agent_keys(parsed.agents, slots)
    found = [line(name, p) for p in unknown if p.path not in config_removed.removed()]
    tool_unknown = parse_tool(_pyproject(repo))[1]
    label = manifest(repo).relative_to(repo).as_posix()
    return found + [line(label, p) for p in tool_unknown if p.path.removeprefix("tool.blueprint.") not in config_removed.removed()]
