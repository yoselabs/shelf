from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, assert_never, cast

from blueprint import listing as listing_mod
from blueprint import reads
from blueprint.config import SettingsConfig
from blueprint.exemption import ExceptionRecord, Shape
from blueprint.model_walk import is_skipped, listed_once
from blueprint.tools import mise as mise_tool

CONFIG_HOMED = frozenset({mise_tool.CONFIG, mise_tool.LOCK})

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.fact_types import Evidence, Fact, Judgement


MOVE = "move this to an [[override]] in .config/blueprint.toml"


def override_toml(
    oid: str, scope: str, reason: str, *, decided_by: str = "agent", expires: date | None = None, adr_number: str = ""
) -> str:
    return ExceptionRecord(Shape.OVERRIDE, oid, scope, reason, expires, decided_by=decided_by, adr=adr_number).toml()


class Verdict(StrEnum):
    NOT_SET_UP = "not set up"
    FAILING = "failing"
    PASSING = "passing"
    NOT_APPLICABLE = "not applicable"
    NOT_CHECKED = "not checked"

    @property
    def is_bad(self) -> bool:
        match self:
            case Verdict.FAILING | Verdict.NOT_SET_UP:
                return True
            case Verdict.PASSING | Verdict.NOT_APPLICABLE | Verdict.NOT_CHECKED:
                return False
            case _:
                assert_never(self)

    @property
    def is_quiet(self) -> bool:
        match self:
            case Verdict.PASSING | Verdict.NOT_APPLICABLE:
                return True
            case Verdict.FAILING | Verdict.NOT_SET_UP | Verdict.NOT_CHECKED:
                return False
            case _:
                assert_never(self)


class FixedBy(StrEnum):
    AUTO = "auto"
    AGENT = "agent"
    OWNER = "owner"


@dataclass(frozen=True)
class Finding:
    set_up: bool | None
    working: bool | None
    evidence: str
    remediation: str = ""
    fixed_by: FixedBy = FixedBy.AGENT
    applicable: bool = True
    blueprint_gap: bool = False

    @property
    def verdict(self) -> Verdict:
        if not self.applicable:
            return Verdict.NOT_APPLICABLE
        if self.set_up is None:
            return Verdict.NOT_CHECKED
        if not self.set_up:
            return Verdict.NOT_SET_UP
        if self.working is None:
            return Verdict.NOT_CHECKED
        return Verdict.PASSING if self.working else Verdict.FAILING


def passing(evidence: str) -> Finding:
    return Finding(set_up=True, working=True, evidence=evidence)


def failing(evidence: str, remediation: str, fixed_by: FixedBy = FixedBy.AGENT) -> Finding:
    return Finding(set_up=True, working=False, evidence=evidence, remediation=remediation, fixed_by=fixed_by)


def not_set_up(evidence: str, remediation: str, fixed_by: FixedBy = FixedBy.AGENT) -> Finding:
    return Finding(set_up=False, working=None, evidence=evidence, remediation=remediation, fixed_by=fixed_by)


def not_checked(reason: str, remediation: str = "", fixed_by: FixedBy = FixedBy.AGENT, *, blueprint_gap: bool = False) -> Finding:
    return Finding(set_up=None, working=None, evidence=reason, remediation=remediation, fixed_by=fixed_by, blueprint_gap=blueprint_gap)


def not_applicable(reason: str) -> Finding:
    return Finding(set_up=None, working=None, evidence=reason, applicable=False)


OVERRIDE_CODES = ("test-data", "remediated", "not-applicable", "not-supported", "not-detected")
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
class Profile:
    kind: str
    surfaces: tuple[str, ...]
    traits: tuple[str, ...]
    stacks: tuple[str, ...]
    tracker: str | None
    frameworks: tuple[tuple[str, str], ...] = ()
    stack_files: tuple[tuple[str, str], ...] = ()
    stack_roots: tuple[tuple[str, str], ...] = ()
    stack_folders: tuple[tuple[str, str], ...] = ()
    edges: tuple[tuple[str, str, str], ...] = ()
    ignore: tuple[str, ...] = ()
    facts: tuple[Fact, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    classified: tuple[Judgement, ...] = ()
    rejected: tuple[Judgement, ...] = ()
    releases: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = ()


def uses_beads(profile: Profile) -> bool:
    return profile.tracker == "beads"


USES_BEADS = "Whether the repo tracks its work in beads (an `applies` predicate)"


_GIT_LOCATION = frozenset(
    {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE"}
)


def without_git_location(env: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in env.items() if k not in _GIT_LOCATION}


@dataclass
class Context:
    repo: Path
    profile: Profile
    env: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    settings: SettingsConfig = field(default_factory=SettingsConfig)
    overrides: tuple[Override, ...] = ()
    today: date | None = None
    notices: list[str] = field(default_factory=list)
    timeouts: list[tuple[tuple[str, ...], float]] = field(default_factory=list, compare=False, repr=False)
    used_overrides: set[tuple[str, str]] = field(default_factory=set, compare=False, repr=False)
    memo: dict[str, object] = field(default_factory=dict, compare=False, repr=False)

    def excused(self, checkpoint_id: str, path: str | None = None, line: int | None = None, service: str | None = None) -> Override | None:
        day = self.today or date.today()  # noqa: DTZ011
        found = next(
            (o for o in self.overrides if o.id == checkpoint_id and o.problem(day) is None and o.covers(path, line, service)),
            None,
        )
        if found is not None:
            self.used_overrides.add((found.id, found.scope))
        return found

    def expiry_hint(self, days: int = 180) -> date:
        return (self.today or date.today()) + timedelta(days=days)  # noqa: DTZ011

    def system_path(self, absolute: str) -> Path:
        return Path(self.env.get("BLUEPRINT_SYSTEM_ROOT", "/")) / absolute.lstrip("/")

    def __getattribute__(self, name: str) -> object:
        if name == "repo":
            reads.everything()
        return super().__getattribute__(name)

    def path(self, rel: str) -> Path:
        reads.file(rel)
        return cast("Path", self.__dict__["repo"]) / rel

    def py_folder(self) -> str:
        roots = dict(self.profile.stack_roots)
        return roots.get("python-uv") or roots.get("python") or "."

    def py(self, name: str) -> str:
        folder = self.py_folder()
        return name if folder == "." else f"{folder}/{name}"

    def located(self, rel: str) -> str:
        reads.file(rel)
        reads.file(f".config/{rel}")
        return f".config/{rel}" if rel in CONFIG_HOMED and (self.__dict__["repo"] / ".config" / rel).is_file() else rel

    def read(self, rel: str) -> str | None:
        rel = self.located(rel)
        key = f"read:{rel}"
        if key not in self.memo:
            p = self.__dict__["repo"] / rel
            self.memo[key] = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None  # lossy-ok: parse
        found = self.memo[key]
        return found if isinstance(found, str) else None

    def toml(self, rel: str) -> dict[str, object]:
        try:
            return tomllib.loads(self.read(rel) or "")
        except tomllib.TOMLDecodeError:
            return {}

    def has(self, tool: str) -> bool:
        return shutil.which(tool, path=self.env.get("PATH")) is not None

    def run(
        self, *argv: str, timeout: float = 120, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str] | None:
        reads.everything()
        key = None if cwd is not None else f"run:{argv}:{sorted((env or self.env).items())}"
        if key is not None and key in self.memo:
            cached = self.memo[key]
            return cached if isinstance(cached, subprocess.CompletedProcess) else None
        done = self.run_fresh(*argv, timeout=timeout, cwd=cwd, env=env)
        if key is not None:
            self.memo[key] = done
        return done

    def run_fresh(
        self, *argv: str, timeout: float = 120, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str] | None:
        reads.everything()
        timeout = max(timeout, float(self.env.get("BLUEPRINT_TIMEOUT", timeout)))
        env = {**without_git_location(env or self.env), **mise_tool.NO_AUTO_INSTALL}
        exe = shutil.which(argv[0], path=env.get("PATH"))
        if exe is None:
            return None
        try:
            return subprocess.run(  # lossy-ok: display
                [exe, *argv[1:]],
                cwd=cwd or self.repo,
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self.timeouts.append((argv, timeout))
            return None

    def not_a_repository(self) -> Finding:
        for argv, seconds in reversed(self.timeouts):
            if argv[0] == "git":
                return not_checked(f"timed out after {seconds:g}s running `{' '.join(argv)}` (machine under load? raise BLUEPRINT_TIMEOUT)")
        return not_checked("not a git repository")

    def listing(self) -> listing_mod.FileListing | None:
        reads.everything()
        key = "listing"
        if key not in self.memo:
            self.memo[key] = listed_once(self.repo, self._ask_listing)
        found = self.memo[key]
        return found if isinstance(found, listing_mod.FileListing) else None

    def _ask_listing(self) -> listing_mod.FileListing | None:
        out = self.git(*listing_mod.LS_FILES)
        return None if out is None else listing_mod.parse(out)

    def git(self, *args: str) -> str | None:
        reads.everything()
        key = f"git:{args}"
        if key not in self.memo:
            done = self.run("git", *args)
            self.memo[key] = done.stdout if done is not None and done.returncode == 0 else None
        found = self.memo[key]
        return found if isinstance(found, str) else None


@dataclass(frozen=True)
class Sub:
    concern: str
    id: str
    statement: str
    finding: Finding
