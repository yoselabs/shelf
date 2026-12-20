"""Blueprint's config, typed: the one reader of `.config/blueprint.toml` and `[tool.blueprint]` (shelf-m9xf.3).

Each table is a frozen dataclass, parsed by one function that takes its keys through `Table`; a key no parse function takes is unknown, and
the audit names it (renamed, removed, mistyped, or newer than this blueprint). The dataclass fields are the schema: there is no second list.
Values keep today's coercion: a value of the wrong type reads as the default, never as a problem (a stricter read is a separate decision).
Parsing is pure: `parse_state` and `parse_tool` take parsed TOML, the file readers below them only read.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING

from blueprint import config_removed, template
from blueprint.config_unknown import Unknown, nearest

if TYPE_CHECKING:
    from pathlib import Path

# The repo-level config lives in `.config/` (ADR 0035); the two older places are still read until the repo moves.
STATE_FILE = ".config/blueprint.toml"
LEGACY_STATE_FILE = "docs/blueprint/blueprint.toml"
ROOT_STATE_FILE = "blueprint.toml"
STATE_FILES = (STATE_FILE, LEGACY_STATE_FILE, ROOT_STATE_FILE)
UNKNOWN = "is not in blueprint's schema (renamed, removed, mistyped, or newer than this blueprint): fix or delete it"
_SLOT = re.compile(r"\{\{([a-z_]+)\}\}")


class Table:
    """A parsed TOML table read key by key; `unknown()` is every key, at any depth, that no reader took."""

    def __init__(self, data: object, at: str) -> None:
        self._data: dict[str, object] = {str(k): v for k, v in data.items()} if isinstance(data, dict) else {}
        self._at = at
        self._taken: set[str] = set()
        self._asked: set[str] = set()
        self._children: list[Table] = []

    def _take(self, key: str) -> object:
        self._asked.add(key)
        self._taken.add(key)
        return self._data.get(key)

    def _path(self, key: str) -> str:
        return f"{self._at}.{key}" if self._at else key

    def text(self, key: str) -> str:
        value = self._take(key)
        return value if isinstance(value, str) else ""

    def texts(self, key: str) -> tuple[str, ...]:
        """An array of strings; any other value, or an array holding a non-string, reads as empty."""
        value = self._take(key)
        items: list[object] = value if isinstance(value, list) else []
        return tuple(v for v in items if isinstance(v, str)) if all(isinstance(v, str) for v in items) else ()

    def flag(self, key: str) -> bool:
        """True only for an explicit TOML `true`."""
        return self._take(key) is True

    def number(self, key: str) -> float | None:
        value = self._take(key)
        return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None

    def count(self, key: str) -> int | None:
        """A whole number of 1 or more, else None (an absent, fractional, boolean or non-positive value caps nothing)."""
        value = self._take(key)
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    def day(self, key: str) -> date | None:
        value = self._take(key)
        return value if isinstance(value, date) else None

    def raw(self, key: str) -> object:
        """The value as parsed, for a reader that judges it itself (a date or an ISO string, a bool switch)."""
        return self._take(key)

    def table(self, key: str) -> Table:
        child = Table(self._take(key), self._path(key))
        self._children.append(child)
        return child

    def tables(self, key: str) -> tuple[Table, ...]:
        value = self._take(key)
        items: list[object] = value if isinstance(value, list) else []
        found = tuple(Table(v, f"{self._path(key)}[{i}]") for i, v in enumerate(items, 1) if isinstance(v, dict))
        self._children += found
        return found

    def names(self) -> tuple[str, ...]:
        """An open table (any key is a name): every key, each taken."""
        self._taken |= set(self._data)
        return tuple(self._data)

    def texts_map(self, key: str) -> dict[str, str]:
        """An open table of strings, `env = {NAME = "value"}`; a non-string value is dropped."""
        child = self.table(key)
        return {k: v for k in child.names() if isinstance(v := child.raw(k), str)}

    def unknown(self) -> list[Unknown]:
        mine = [
            Unknown(self._path(k), nearest(k, self._asked, f"{self._at}." if self._at else "")) for k in self._data if k not in self._taken
        ]
        return [*mine, *(p for c in self._children for p in c.unknown())]


@dataclass(frozen=True)
class Generated:
    """One `[[tool.blueprint.gate.generated]]`: a command that writes committed files."""

    name: str
    command: str
    outputs: tuple[str, ...]
    reads: tuple[str, ...]
    needs: tuple[str, ...]


@dataclass(frozen=True)
class GateConfig:
    """`[tool.blueprint.gate]`."""

    adr_index: bool = False
    release_gate: bool = False
    lint_paths: tuple[str, ...] = ()
    spell_paths: tuple[str, ...] = ()
    steps: tuple[str, ...] = ()
    image_pins: bool = False
    image_pin_contexts: tuple[str, ...] = ()
    image_pin_exempt: tuple[str, ...] = ()
    generated: tuple[Generated, ...] = ()
    preflight: tuple[str, ...] = ()


@dataclass(frozen=True)
class UnitConfig:
    """One `[tool.blueprint.test.units.<name>]`."""

    paths: tuple[str, ...] = ()
    rest: bool = False
    reads: tuple[str, ...] = ()


@dataclass(frozen=True)
class TestConfig:
    """`[tool.blueprint.test]`."""

    coverage: str = ""
    floor: float | None = None
    pytest_args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict[str, str])
    marks: str = ""
    randomize: bool = False
    workers: int | None = None
    units: dict[str, UnitConfig] = field(default_factory=dict[str, UnitConfig])


@dataclass(frozen=True)
class VerifyConfig:
    """`[tool.blueprint.verify]`."""

    pure_core: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()


@dataclass(frozen=True)
class WaiverEntry:
    """One `[[tool.blueprint.waivers]]` as written; `blueprint.waivers` judges it."""

    id: str
    reason: str
    since: object
    until: object
    project: str
    # ADR 0042: the owner's yes. `decided_by` is "owner"; `confirmed_on` is the day they said it.
    decided_by: str = ""
    confirmed_on: object = None


@dataclass(frozen=True)
class ToolConfig:
    """`[tool.blueprint]` of the Python stack's pyproject.toml."""

    gate: GateConfig = GateConfig()
    test: TestConfig = TestConfig()
    verify: VerifyConfig = VerifyConfig()
    waivers: tuple[WaiverEntry, ...] = ()


@dataclass(frozen=True)
class OverrideEntry:
    """One `[[override]]` as written; `blueprint.profile` judges it."""

    id: str
    scope: str
    reason: str
    expires: object
    adr: str
    decided_by: str
    project: str
    code: str
    confirmed_on: object = None


@dataclass(frozen=True)
class IgnoreEntry:
    """One old-shape `[[profile.ignore]]`, read until it moves to an override."""

    path: str
    reason: str
    expires: object
    adr: str


@dataclass(frozen=True)
class JudgementEntry:
    """One `[[profile.classified]]` or `[[profile.rejected]]`."""

    claim: str
    where: str
    reason: str
    decided_by: str


@dataclass(frozen=True)
class EdgeEntry:
    """One `[[edge]]`: contact between two stacks through a contract file."""

    source: str
    target: str
    via: str
    reason: str


@dataclass(frozen=True)
class ModuleEntry:
    """One `[[module]]`: a code folder the repo states as a just module; `frameworks` is as parsed, judged by `module_decl`."""

    path: str
    stack: str
    frameworks: object
    name: str
    build: str = ""


@dataclass(frozen=True)
class SharedEntry:
    """One `[[shared]]`: a folder two modules read (fixtures), which the layout row leaves where it is; `reason` says why it stays."""

    path: str
    reason: str


@dataclass(frozen=True)
class ReleaseEntry:
    """One `[[release]]`: an artifact the repo ships (a zip or a folder), judged by `release.content` (shelf-nbmm.67)."""

    artifact: str
    build: str = ""
    deny: tuple[str, ...] = ()
    allow: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValueEntry:
    """One `[[values]]`: a ranked value, rank 1 first; `tag` is the short mark a review writes instead of explaining."""

    name: str
    tag: str
    text: str


@dataclass(frozen=True)
class RatchetEntry:
    """One `[[ratchet]]`: a name and the command (argv, no shell) whose output is the number or numbers that may only shrink."""

    name: str
    command: tuple[str, ...]
    # An adoption baseline (a frozen count) is an exception: it needs `until` and the owner's yes (ratchet_baseline.py).
    baseline: bool = field(default=False)
    until: date | None = None
    decided_by: str = ""
    confirmed_on: date | None = None


@dataclass(frozen=True)
class ProtectedEntry:
    """One `[[protected]]`: a file (an fnmatch pattern) that judges the agent's work, what it may do to it and when it must stop."""

    path: str
    may: str
    stop: str


@dataclass(frozen=True)
class ProfileConfig:
    """`[profile]`: the profile as declared."""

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
    """`[settings]`: per-check knobs."""

    worktree_sync_hours: float | None = None
    clean_clone_seconds: float | None = None
    beads: bool = False  # `blueprint apply` also sets up beads (`bd init --skip-hooks`)
    no_hooks: bool = False  # `blueprint apply` writes no hook config and installs no git hooks
    allow: tuple[str, ...] = ()  # the repo's additions to the read-only command allowlist (`permissions.allow`)


@dataclass(frozen=True)
class StateConfig:
    """The repo's blueprint.toml."""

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


def _waivers(t: Table) -> tuple[WaiverEntry, ...]:
    return tuple(
        WaiverEntry(
            w.text("id"), w.text("reason"), w.raw("since"), w.raw("until"), w.text("project"), w.text("decided_by"), w.raw("confirmed_on")
        )
        for w in t.tables("waivers")
    )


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
    """The typed blueprint.toml and the dotted paths of its unknown keys."""
    t = Table(data, "")
    settings = t.table("settings")
    plugins = t.table("plugins")
    agents = t.table("agents")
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
    )
    return state, t.unknown()


def _gate(t: Table) -> GateConfig:
    return GateConfig(
        t.flag("adr-index"),
        t.flag("release-gate"),
        t.texts("lint-paths"),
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
    )


def _unit(t: Table) -> UnitConfig:
    return UnitConfig(t.texts("paths"), t.flag("rest"), t.texts("reads"))


def _test_table(t: Table) -> TestConfig:
    units = t.table("units")
    return TestConfig(
        t.text("coverage"),
        t.number("floor"),
        t.texts("pytest-args"),
        t.texts_map("env"),
        t.text("marks"),
        t.flag("randomize"),
        t.count("workers"),
        {name: _unit(units.table(name)) for name in units.names()},
    )


def parse_tool(pyproject: object) -> tuple[ToolConfig, list[Unknown]]:
    """The typed `[tool.blueprint]` of one parsed pyproject.toml and the dotted paths of its unknown keys."""
    t = Table(pyproject, "").table("tool").table("blueprint")
    verify = VerifyConfig(*map(t.table("verify").texts, ("pure-core", "platforms")))
    return ToolConfig(_gate(t.table("gate")), _test_table(t.table("test")), verify, _waivers(t)), t.unknown()


def manifest(repo: Path) -> Path:
    """The Python stack's `pyproject.toml`: the repo's own at the root, else the one in the folder below it (ADR 0034)."""
    from blueprint.model import python_folder  # noqa: PLC0415 -- model imports config for the Context's settings

    return repo / (python_folder(repo) or ".") / "pyproject.toml"


def _read(path: Path) -> dict[str, object] | Exception:
    """The parsed file, or the error that stopped it (a missing or broken file is another check's problem)."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        return exc


def tool(repo: Path) -> tuple[ToolConfig, list[Unknown]]:
    """`[tool.blueprint]` of the Python stack's pyproject.toml (its folder's, ADR 0034) and its unknown keys; defaults when unreadable."""
    data = _read(manifest(repo))
    return parse_tool(data) if isinstance(data, dict) else (ToolConfig(), [])


def state_files(repo: Path) -> list[str]:
    """The state files present in `repo`, newest place first (more than one is a problem `profile.load_state` names)."""
    return [n for n in STATE_FILES if (repo / n).is_file()]


def state_paths(repo: Path) -> list[str]:
    """Occupied state locations, including directories and dangling symlinks, newest place first."""
    return [n for n in STATE_FILES if (repo / n).exists() or (repo / n).is_symlink()]


def config_escapes_repo(repo: Path) -> bool:
    """True when `.config` is a symlink that resolves outside the repo: init refuses to write the state through it."""
    parent = (repo / STATE_FILE).parent
    return parent.is_symlink() and not parent.resolve().is_relative_to(repo.resolve())


def validate_state_move(repo: Path) -> None:
    """Refuse occupied, linked or malformed state locations before init writes anything."""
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
    """Move one valid legacy state file losslessly; refuse conflicting locations or malformed TOML before writing."""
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
                raise error from leftover  # the rename's own error is the one the owner needs
        raise
    return [f"{name} -> {STATE_FILE}"]


def state(repo: Path) -> tuple[StateConfig, list[Unknown], str | None]:
    """The repo's blueprint.toml, its unknown keys and its repo-relative name; defaults when absent or unreadable."""
    name = next(iter(state_files(repo)), None)
    data = _read(repo / name) if name else None
    if not isinstance(data, dict):
        return StateConfig(), [], name
    parsed, unknown = parse_state(data)
    return parsed, unknown, name


def _slots() -> set[str] | None:
    """Every `{{name}}` of the installed agent-doc templates; None when they are not installed."""
    folder = template.templates_dir()
    if folder is None:
        return None
    return {m for p in sorted(folder.rglob("*.md")) for m in _SLOT.findall(p.read_text(encoding="utf-8"))} - {"stack_rows"}


def problems(repo: Path, *, agent_slots: set[str] | None = None) -> list[str]:
    """One line per key of the repo's blueprint.toml or `[tool.blueprint]` that blueprint does not read."""
    parsed, unknown, name = state(repo)
    if name and (slots := _slots() if agent_slots is None else agent_slots) is not None:
        unknown += [Unknown(f"agents.{k}", nearest(k, slots, "agents.")) for k in parsed.agents if k not in slots]
    dropped = config_removed.removed()  # the row `stack.removed-config-keys` names these and `apply` deletes them
    found = [_unknown_line(name, p) for p in unknown if p.path not in dropped]
    _, tool_unknown = tool(repo)
    label = manifest(repo).relative_to(repo).as_posix()
    return found + [_unknown_line(label, p) for p in tool_unknown]


def _unknown_line(file: str | None, key: Unknown) -> str:
    return f"{file}: `{key.path}` {UNKNOWN}" + (f" (nearest valid key: `{key.nearest}`)" if key.nearest else "")
