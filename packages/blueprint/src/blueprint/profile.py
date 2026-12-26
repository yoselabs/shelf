from __future__ import annotations

import os
import posixpath
import re
import tomllib
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path

from blueprint.config import (
    LEGACY_STATE_FILE,
    ROOT_STATE_FILE,
    STATE_FILE,
    EdgeEntry,
    IgnoreEntry,
    JudgementEntry,
    OverrideEntry,
    ProfileConfig,
    SettingsConfig,
    SharedEntry,
    parse_state,
    state_files,
)
from blueprint.exemption import DETECTION, ExceptionRecord, Shape
from blueprint.facts import KINDS, SURFACES, TRAITS, Judgement, detect_facts, judgement_problem, package_json, runtime_dependencies
from blueprint.model import (
    SKIP_DIRS,
    Context,
    Profile,
    is_skipped,
    override_toml,
    toml_table,
    walk,
)
from blueprint.model_walk import python_folder
from blueprint.module_decl import Module, load_modules
from blueprint.stack_manifests import (
    COMPOSE_FILES,
    detect_stacks,
    detected_stack_roots,
    manifest_files,
    manifest_folders,
    manifest_roots,
    python_stack_folder,
    stack_file_list,
)
from blueprint.waivers import Waiver
from blueprint.waivers import load as load_waivers

__all__ = [
    "COMPOSE_FILES",
    "LEGACY_STATE_FILE",
    "ROOT_STATE_FILE",
    "STATE_FILE",
    "detect_stacks",
    "detected_stack_roots",
    "python_stack_folder",
    "stack_file_list",
]
OVERRIDE_CODES = ("test-data", "remediated", "not-applicable", "not-supported", "not-detected")


def justification_problem(what: str, reason: str, expires: date | None, adr_number: str) -> str | None:
    if not reason.strip():
        return f"{what} has no reason"
    if expires is None and not adr_number:
        return f"{what} needs an expires date, or an adr citing the decision record"
    return None


DECIDERS = ("owner", "agent")
_LINE_SCOPE = re.compile(r"^(?P<path>.+):(?P<line>\d+)$")


@dataclass(frozen=True)
class Override:
    id: str
    reason: str
    scope: str = ""
    code: str = ""
    decided_by: str = "unknown"
    expires: date | None = None
    adr: str = ""
    unjustified: str | None = None
    project: str = ""
    confirmed_on: date | None = None

    @property
    def record(self) -> ExceptionRecord:
        return ExceptionRecord(
            Shape.OVERRIDE,
            self.id,
            self.scope,
            self.reason,
            self.expires,
            decided_by=self.decided_by,
            confirmed_on=self.confirmed_on,
            adr=self.adr,
            project=self.project,
        )

    def problem(self, today: date) -> str | None:
        if self.code and self.code not in OVERRIDE_CODES:
            return f"override code {self.code!r} is not one of {', '.join(OVERRIDE_CODES)}"
        if self.unjustified:
            return self.unjustified
        if self.expires is not None and self.expires < today:
            return f"override expired {self.expires.isoformat()}"
        return None

    @property
    def lasts(self) -> str:
        return f"until {self.expires.isoformat()}" if self.expires is not None else f"by ADR {self.adr}"

    def covers(self, path: str | None, line: int | None, service: str | None) -> bool:
        if not self.scope:
            return False
        if self.project not in {"", "."} and path is not None and not is_skipped(path, (self.project,)):
            return False
        if self.scope.startswith("service:"):
            return service is not None and self.scope.removeprefix("service:") == service
        if path is None:
            return False
        if (m := _LINE_SCOPE.match(self.scope)) is not None:
            return line is not None and line == int(m.group("line")) and is_skipped(path, (m.group("path"),))
        return is_skipped(path, (self.scope,))

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "scope": self.scope,
            **({"project": self.project} if self.project else {}),
            "reason": self.reason,
            "decided_by": self.decided_by,
            "expires": self.expires.isoformat() if self.expires is not None else None,
            "adr": self.adr,
            "problem": self.unjustified,
        }


@dataclass(frozen=True)
class State:
    declared: ProfileConfig
    overrides: tuple[Override, ...]
    settings: SettingsConfig
    problems: tuple[str, ...]
    skip: tuple[str, ...] = ()
    notices: tuple[str, ...] = ()
    classified: tuple[Judgement, ...] = ()
    rejected: tuple[Judgement, ...] = ()
    edges: tuple[tuple[str, str, str], ...] = ()
    plugins: tuple[tuple[str, bool], ...] = ()
    waivers: tuple[Waiver, ...] = ()
    modules: tuple[Module, ...] = ()
    releases: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = ()
    shared: tuple[str, ...] = ()


def _load_plugin_switches(declared: dict[str, object], problems: list[str]) -> tuple[tuple[str, bool], ...]:
    from blueprint.plugins import load_plugins  # noqa: PLC0415

    known = load_plugins()
    switches: list[tuple[str, bool]] = []
    for name, value in declared.items():
        if name not in known:
            problems.append(f"[plugins] {name!r} is not a plugin (known: {', '.join(sorted(known))})")
        elif not isinstance(value, bool):
            problems.append(f"[plugins] {name} must be true or false, not {value!r}")
        else:
            switches.append((name, value))
    return tuple(switches)


def _load_edges(declared: tuple[EdgeEntry, ...], problems: list[str]) -> tuple[tuple[str, str, str], ...]:
    edges: list[tuple[str, str, str]] = []
    for raw in declared:
        parts = (raw.source.strip(), raw.target.strip(), raw.via.strip())
        if not all(parts) or not raw.reason.strip():
            problems.append(f"edge {raw!r} needs from, to (stacks), via (the contract file) and a reason")
        else:
            edges.append((parts[0], parts[1], parts[2]))
    return tuple(edges)


def _load_judgements(declared: ProfileConfig, problems: list[str]) -> tuple[tuple[Judgement, ...], tuple[Judgement, ...]]:
    loaded: dict[str, list[Judgement]] = {"classified": [], "rejected": []}
    given: dict[str, tuple[JudgementEntry, ...]] = {"classified": declared.classified, "rejected": declared.rejected}
    for kind, found in loaded.items():
        for raw in given[kind]:
            judgement, problem = judgement_problem(kind, raw.claim, raw.reason, raw.where, raw.decided_by or "agent")
            if problem:
                problems.append(problem)
            elif judgement is not None:
                found.append(judgement)
    return tuple(loaded["classified"]), tuple(loaded["rejected"])


def _load_override(raw: OverrideEntry, problems: list[str]) -> Override | None:
    record = Shape.OVERRIDE.parse(asdict(raw))
    oid, scope, reason, expires = record.row, record.subject, record.reason, record.until
    if not oid:
        problems.append("an override has no id")
        return None
    decided_by = record.decided_by or "unknown"
    what = f"override {oid!r}" + (f" ({scope})" if scope else "")
    unjustified = justification_problem(what, reason, expires, record.adr)
    if unjustified is None and decided_by not in (*DECIDERS, "unknown"):
        unjustified = f"{what}: decided_by {decided_by!r} is not one of {', '.join(DECIDERS)}"
    if unjustified is None and oid == DETECTION and not scope:
        unjustified = f"{what} needs a scope: the path glob detection skips"
    if unjustified:
        problems.append(unjustified)
    return Override(oid, reason, scope, raw.code, decided_by, expires, record.adr, unjustified, record.project, record.confirmed_on)


def _legacy_ignore(raw: IgnoreEntry, today: date, problems: list[str]) -> tuple[Override | None, str]:
    record = Shape.IGNORE.parse(asdict(raw))
    path, expires, adr_number, why = record.subject, record.until, record.adr, record.reason
    problem = (
        f"ignore entry has no path (reason: {why!r})" if not path else justification_problem(f"ignore {path!r}", why, expires, adr_number)
    )
    if problem is None and expires is not None and expires < today:
        problem = f"ignore {path!r} expired {expires.isoformat()}"
    if problem:
        problems.append(problem)
    if not path:
        return None, ""
    replacement = override_toml(DETECTION, path, why, expires=expires, adr_number=adr_number)
    notice = (
        f"[[profile.ignore]] path = {path!r} still works but is the old shape: move it to an [[override]] in "
        f"{STATE_FILE}, then delete the ignore:\n{replacement}"
    )
    return Override(DETECTION, why, path, "", "agent", expires, adr_number, problem), notice


def load_state(repo: Path, today: date | None = None) -> State:
    present = state_files(repo)
    path = repo / (present[0] if present else STATE_FILE)
    today = today or date.today()  # noqa: DTZ011
    if len(present) > 1:
        others = [name for name in present if name != STATE_FILE]
        if STATE_FILE in present:
            fix = f"merge {' and '.join(others)} into {STATE_FILE}, then `git rm` {'it' if len(others) == 1 else 'them'}"
        else:
            fix = f"git mv {others[0]} {STATE_FILE}, merge {others[1]} into it, then `git rm` {others[1]}"
        return State(ProfileConfig(), (), SettingsConfig(), (f"{' and '.join(present)} both exist: keep one, in {STATE_FILE} ({fix})",))
    if not path.is_file():
        waivers = load_waivers(repo, (), today)
        return State(ProfileConfig(), (), SettingsConfig(), tuple(w.problem for w in waivers if w.problem), waivers=waivers)
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as exc:
        return State(ProfileConfig(), (), SettingsConfig(), (f"{path.relative_to(repo).as_posix()} is not valid TOML: {exc}",))
    state, _ = parse_state(data)
    waivers = load_waivers(repo, state.waivers, today)
    problems: list[str] = [w.problem for w in waivers if w.problem]
    overrides = [o for raw in state.overrides if (o := _load_override(raw, problems)) is not None]
    declared = state.profile
    notices: list[str] = []
    for raw in declared.ignore:
        legacy, notice = _legacy_ignore(raw, today, problems)
        if legacy is not None:
            overrides.append(legacy)
            notices.append(notice)
    skip = tuple(o.scope for o in overrides if o.id == DETECTION and o.scope and o.problem(today) is None)
    problems += [
        f"detection override {o.scope!r}: {o.problem(today)}"
        for o in overrides
        if o.id == DETECTION and o.scope and o.unjustified is None and o.problem(today)
    ]
    classified, rejected = _load_judgements(declared, problems)
    edges = _load_edges(state.edges, problems)
    switches = _load_plugin_switches(state.plugins, problems)
    modules = load_modules(state.modules, problems)
    shared = _load_shared(state.shared, problems)
    return State(
        declared,
        tuple(overrides),
        state.settings,
        tuple(problems),
        skip,
        tuple(notices),
        classified,
        rejected,
        edges,
        switches,
        waivers,
        modules,
        tuple((r.artifact, r.build, r.deny, r.allow) for r in state.releases),
        shared,
    )


def _load_shared(entries: tuple[SharedEntry, ...], problems: list[str]) -> tuple[str, ...]:
    kept: list[str] = []
    for entry in entries:
        record = Shape.SHARED.parse(asdict(entry))
        path = posixpath.normpath(record.subject or ".")
        if path in {".", ""} or path.startswith(("/", "..")):
            problems.append(f"shared path {entry.path!r} must be a folder inside the repo, below its root")
        elif not record.reason.strip():
            problems.append(f"shared {path!r} needs a reason: why the folder stays at the root (what two modules read from it)")
        else:
            kept.append(path)
    return tuple(kept)


def _evidence_files(files: list[str]) -> str:
    return ", ".join(files[:3]) + (f" and {len(files) - 3} more" if len(files) > 3 else "")


@dataclass(frozen=True)
class Marker:
    file: str
    folder: str = ""

    def root(self, found: Path) -> Path | None:
        if not self.folder:
            return found.parent
        return found.parent.parent if found.parent.name == self.folder else None


FRAMEWORK_MARKERS = {
    "godot": Marker("project.godot"),
    "unity": Marker("ProjectVersion.txt", "ProjectSettings"),
    "vite": Marker("vite.config.*"),
}


@dataclass(frozen=True)
class DependencyRule:
    deps: tuple[str, ...]
    used: tuple[str, ...]


FRAMEWORK_DEPENDENCIES = {"mcp": DependencyRule(deps=("fastmcp", "fastmcp-slim"), used=("FastMCP(",))}
_NOT_SOURCE = SKIP_DIRS | {"tests", "test"}


def _source_uses(folder: Path, needles: tuple[str, ...]) -> bool:
    for here, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in _NOT_SOURCE]
        for name in files:
            if name.endswith(".py") and any(
                n in (Path(here) / name).read_text(encoding="utf-8", errors="replace") for n in needles
            ):  # lossy-ok: parse
                return True
    return False


def detect_frameworks(repo: Path, skip: tuple[str, ...] = (), *, kind: str = "application") -> tuple[tuple[str, str], ...]:
    found: list[tuple[str, str]] = []
    for name, marker in FRAMEWORK_MARKERS.items():
        roots = (marker.root(p) for p in walk(repo, marker.file, 5 if marker.folder else 4, skip))
        found += [(name, str(r.relative_to(repo)) or ".") for r in roots if r is not None]
    for name, rule in () if kind == "library" else FRAMEWORK_DEPENDENCIES.items():
        for pyproject in walk(repo, "pyproject.toml", 4, skip):
            if runtime_dependencies(pyproject) & set(rule.deps) and _source_uses(pyproject.parent, rule.used):
                found.append((name, str(pyproject.parent.relative_to(repo)) or "."))
    return tuple(found)


def _detect_kind(repo: Path, skip: tuple[str, ...] = ()) -> str:
    pyproject = repo / (python_folder(repo, skip) or ".") / "pyproject.toml"
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text())
        if "workspace" in toml_table(data, "tool", "uv") and not toml_table(data, "project").get("scripts"):
            return "library"
    if (repo / "package.json").is_file():
        manifest = package_json(repo / "package.json")
        if manifest.get("workspaces") and not manifest.get("bin"):
            return "library"
    if walk(repo, "*.tf", 2, skip) or (repo / "ansible.cfg").is_file():
        return "infrastructure"
    return "application"


def detect(repo: Path, state: State, memo: dict[str, object] | None = None) -> Profile:
    profile = manifest_profile(repo, state)
    facts, evidence = detect_facts(Context(repo, profile, memo=memo if memo is not None else {}))
    claims = (*(f.claim for f in facts), *(j.claim for j in state.classified))
    return replace(
        profile,
        kind=profile.kind if state.declared.kind else next((j.claim for j in state.classified if j.claim in KINDS), profile.kind),
        surfaces=_joined(profile.surfaces, claims, SURFACES),
        traits=_joined(profile.traits, claims, TRAITS),
        facts=facts,
        evidence=evidence,
        classified=state.classified,
        rejected=state.rejected,
    )


def _merged_frameworks(declared: dict[str, str], detected: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    return (*declared.items(), *((name, root) for name, root in detected if name not in declared))


def manifest_profile(repo: Path, state: State) -> Profile:
    declared = state.declared
    skip = state.skip
    declared_stacks = declared.stacks
    detected = manifest_files(repo, skip)
    found: dict[str, list[str]] = {} if declared_stacks else detected
    stack_files = (
        tuple((s, f"declared in {STATE_FILE}") for s in declared_stacks)
        if declared_stacks
        else tuple((s, _evidence_files(files)) for s, files in found.items())
    )
    kind = declared.kind or _detect_kind(repo, skip)
    return Profile(
        kind=kind,
        surfaces=declared.surfaces,
        traits=declared.traits,
        stacks=declared_stacks or tuple(found),
        tracker="beads" if (repo / ".beads").is_dir() else (declared.tracker or None),
        frameworks=_merged_frameworks(declared.frameworks, detect_frameworks(repo, skip, kind=kind)),
        stack_files=stack_files,
        stack_roots=manifest_roots(detected),
        stack_folders=manifest_folders(detected),
        edges=state.edges,
        ignore=skip,
        releases=state.releases,
    )


def _joined(declared: tuple[str, ...], claims: tuple[str, ...], among: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*declared, *(c for c in claims if c in among))))
