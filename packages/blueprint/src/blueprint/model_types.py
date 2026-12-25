"""The result every check returns, and what a check reads through: Finding, Profile, Context.

Split out of model.py (shelf-caap.2); `blueprint.model` re-exports it.
"""

from __future__ import annotations

import os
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
from blueprint.model_walk import listed_once
from blueprint.tools import mise as mise_tool

# Files that moved to `.config/` (ADR 0035): read there first, at the root second, while repos on older pins move.
CONFIG_HOMED = frozenset({mise_tool.CONFIG, mise_tool.LOCK})

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.facts import Evidence, Fact, Judgement
    from blueprint.profile import Override


# What a check tells the owner when it finds an old in-file marker.
MOVE = "move this to an [[override]] in .config/blueprint.toml"


def override_toml(
    oid: str, scope: str, reason: str, *, decided_by: str = "agent", expires: date | None = None, adr_number: str = ""
) -> str:
    """The `[[override]]` table to paste into blueprint.toml."""
    return ExceptionRecord(Shape.OVERRIDE, oid, scope, reason, expires, decided_by=decided_by, adr=adr_number).toml()


class Verdict(StrEnum):
    """What one run recorded for one checkpoint (CONTEXT.md: verdict)."""

    NOT_SET_UP = "not set up"
    FAILING = "failing"
    PASSING = "passing"
    NOT_APPLICABLE = "not applicable"
    NOT_CHECKED = "not checked"

    @property
    def is_bad(self) -> bool:
        """Owes work: the checkpoint is failing or not set up."""
        match self:
            case Verdict.FAILING | Verdict.NOT_SET_UP:
                return True
            case Verdict.PASSING | Verdict.NOT_APPLICABLE | Verdict.NOT_CHECKED:
                return False
            case _:
                assert_never(self)

    @property
    def is_quiet(self) -> bool:
        """Nothing to say: the checkpoint passes or does not apply."""
        match self:
            case Verdict.PASSING | Verdict.NOT_APPLICABLE:
                return True
            case Verdict.FAILING | Verdict.NOT_SET_UP | Verdict.NOT_CHECKED:
                return False
            case _:
                assert_never(self)


class FixedBy(StrEnum):
    """Who applies the remediation: the engine (`blueprint fix`), an agent, or the owner."""

    AUTO = "auto"
    AGENT = "agent"
    OWNER = "owner"


@dataclass(frozen=True)
class Finding:
    """What a check saw. `set_up`/`working` are None when the check could not tell."""

    set_up: bool | None
    working: bool | None
    evidence: str
    remediation: str = ""
    fixed_by: FixedBy = FixedBy.AGENT
    applicable: bool = True
    # The blueprint itself cannot judge this yet (a stack with no profile, a role its profile leaves
    # untested). Reported every run, never a pass, but not the repo's fault: the exit code ignores it.
    blueprint_gap: bool = False

    @property
    def verdict(self) -> Verdict:
        """The verdict the two answers give."""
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
    """Set up and working."""
    return Finding(set_up=True, working=True, evidence=evidence)


def failing(evidence: str, remediation: str, fixed_by: FixedBy = FixedBy.AGENT) -> Finding:
    """Set up, not working."""
    return Finding(set_up=True, working=False, evidence=evidence, remediation=remediation, fixed_by=fixed_by)


def not_set_up(evidence: str, remediation: str, fixed_by: FixedBy = FixedBy.AGENT) -> Finding:
    """Absent."""
    return Finding(set_up=False, working=None, evidence=evidence, remediation=remediation, fixed_by=fixed_by)


def not_checked(reason: str, remediation: str = "", fixed_by: FixedBy = FixedBy.AGENT, *, blueprint_gap: bool = False) -> Finding:
    """The check could not run; the reason is the evidence. Never a pass."""
    return Finding(set_up=None, working=None, evidence=reason, remediation=remediation, fixed_by=fixed_by, blueprint_gap=blueprint_gap)


def not_applicable(reason: str) -> Finding:
    """The checkpoint does not concern this repo."""
    return Finding(set_up=None, working=None, evidence=reason, applicable=False)


@dataclass(frozen=True)
class Profile:
    """What the repo is (CONTEXT.md: repo kind, surface, trait, stack profile)."""

    kind: str
    surfaces: tuple[str, ...]
    traits: tuple[str, ...]
    stacks: tuple[str, ...]
    tracker: str | None
    # Frameworks on top of a stack (a game engine, a web framework), each with the folder it lives in
    # relative to the repo root: (("godot", "src/Game.Godot"),).
    frameworks: tuple[tuple[str, str], ...] = ()
    # Each detected stack with the files that set it (or "declared in .config/blueprint.toml"), so a
    # wrong stack can be traced to the file that caused it.
    stack_files: tuple[tuple[str, str], ...] = ()
    # The folder each detected stack's manifest sits in ("." unless a stack lives in a subfolder: web/package.json -> "web").
    stack_roots: tuple[tuple[str, str], ...] = ()
    # Every (stack, folder) the manifests sit in: `stack_roots` keeps the first folder per stack, this one all of them (shelf-nbmm.66).
    stack_folders: tuple[tuple[str, str], ...] = ()
    # Declared contact between stacks sharing the repo (`[[edge]]` in blueprint.toml): (from stack, to stack, contract file).
    edges: tuple[tuple[str, str, str], ...] = ()
    # Paths the repo declared throwaway or vendored (a `detection` [[override]]): detection and role globs skip them.
    ignore: tuple[str, ...] = ()
    # What detection read (blueprint.facts): reported, not yet acted on. Declared surfaces and traits stay as declared.
    facts: tuple[Fact, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    # The recorded judgement on them (`[[profile.classified]]`, `[[profile.rejected]]`).
    classified: tuple[Judgement, ...] = ()
    rejected: tuple[Judgement, ...] = ()
    # `[[release]]`: the artifacts the repo ships, as (artifact, build, deny, allow); `release.content` judges them.
    releases: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = ()


def uses_beads(profile: Profile) -> bool:
    """Whether the repo tracks its work in beads (an `applies` predicate)."""
    return profile.tracker == "beads"


uses_beads.__doc__ = "Whether the repo tracks its work in beads (an `applies` predicate)."


# Set by git for a hook (the pre-push gate runs blueprint): inherited, they send every `git` blueprint runs, a sandbox's
# `git init` included, to the hook's repository instead of the folder it runs in. From a worktree that set core.bare on
# the main clone (2026-10-12). Each check finds its repo by its cwd instead.
_GIT_LOCATION = frozenset(
    {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE"}
)


def without_git_location(env: Mapping[str, str]) -> dict[str, str]:
    """`env` minus the variables that pin git to one repository: each git call finds its own from its cwd."""
    return {k: v for k, v in env.items() if k not in _GIT_LOCATION}


@dataclass
class Context:
    """What a check reads through: the repo, its profile, and processes run with a timeout."""

    repo: Path
    profile: Profile
    env: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    settings: SettingsConfig = field(default_factory=SettingsConfig)
    # Every [[override]] of .config/blueprint.toml, and the day it is judged on (an expired one excuses nothing).
    overrides: tuple[Override, ...] = ()
    today: date | None = None
    # Old shapes a check still honoured, each with the text that replaces it: reported, never failing (Run.notices).
    notices: list[str] = field(default_factory=list)
    timeouts: list[tuple[tuple[str, ...], float]] = field(default_factory=list, compare=False, repr=False)
    # `(id, scope)` of every scoped override that excused an offender this run: one never in here excused nothing.
    used_overrides: set[tuple[str, str]] = field(default_factory=set, compare=False, repr=False)
    # Answers computed once per run (the gate graph: one `just --dump` instead of one per checkpoint that asks). The repo does not
    # change while a run reads it, so a key is never invalidated.
    memo: dict[str, object] = field(default_factory=dict, compare=False, repr=False)

    def excused(self, checkpoint_id: str, path: str | None = None, line: int | None = None, service: str | None = None) -> Override | None:
        """The justified, unexpired, scoped override that excuses this offender of `checkpoint_id`, or None.

        A check asks per offender (a file, a line, a compose service) and drops the ones excused, then names the
        override in its evidence. An override without a scope is not asked here: the runner applies it to the whole row.
        """
        day = self.today or date.today()  # noqa: DTZ011 -- override expiry is a calendar date in the owner's zone
        found = next(
            (o for o in self.overrides if o.id == checkpoint_id and o.problem(day) is None and o.covers(path, line, service)),
            None,
        )
        if found is not None:
            self.used_overrides.add((found.id, found.scope))
        return found

    def expiry_hint(self, days: int = 180) -> date:
        """A date to put in the override a check tells the owner to write: a temporary exception, `days` out."""
        return (self.today or date.today()) + timedelta(days=days)  # noqa: DTZ011 -- a calendar date in the owner's zone

    def system_path(self, absolute: str) -> Path:
        """An absolute machine path (`/usr/local/share/dotnet`), under BLUEPRINT_SYSTEM_ROOT when a test sets one.

        Why: a check that looks at well-known install locations would otherwise judge the developer's own machine.
        """
        return Path(self.env.get("BLUEPRINT_SYSTEM_ROOT", "/")) / absolute.lstrip("/")

    def __getattribute__(self, name: str) -> object:
        if name == "repo":  # a check that holds the root can look anywhere
            reads.everything()
        return super().__getattribute__(name)

    def path(self, rel: str) -> Path:
        """`rel` inside the repo."""
        reads.file(rel)
        return cast("Path", self.__dict__["repo"]) / rel

    def py_folder(self) -> str:
        """The folder of the Python stack ("." at the root, `backend` below it; ADR 0034)."""
        roots = dict(self.profile.stack_roots)
        return roots.get("python-uv") or roots.get("python") or "."

    def py(self, name: str) -> str:
        """`name` inside the Python stack's folder, repo-relative: `pyproject.toml`, or `backend/pyproject.toml` in `backend/`."""
        folder = self.py_folder()
        return name if folder == "." else f"{folder}/{name}"

    def located(self, rel: str) -> str:
        """`rel`, or `.config/<rel>` when `rel` moves there (`mise.toml`, `mise.lock`) and is there: the new place wins."""
        reads.file(rel)
        reads.file(f".config/{rel}")
        return f".config/{rel}" if rel in CONFIG_HOMED and (self.__dict__["repo"] / ".config" / rel).is_file() else rel

    def read(self, rel: str) -> str | None:
        """The text of `rel` (`located`), or None when it is not a file. Read once per run: the repo does not change mid-run."""
        rel = self.located(rel)
        key = f"read:{rel}"
        if key not in self.memo:
            p = self.__dict__["repo"] / rel
            self.memo[key] = (
                p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
            )  # lossy-ok: parse: the text is matched for a yes/no or one value, never stored or hashed
        found = self.memo[key]
        return found if isinstance(found, str) else None

    def toml(self, rel: str) -> dict[str, object]:
        """The parsed TOML file `rel`; empty when it is absent or not valid TOML (the checks that need it report that themselves)."""
        try:
            return tomllib.loads(self.read(rel) or "")
        except tomllib.TOMLDecodeError:
            return {}

    def has(self, tool: str) -> bool:
        """Whether `tool` is on this context's PATH."""
        return shutil.which(tool, path=self.env.get("PATH")) is not None

    def run(
        self, *argv: str, timeout: float = 120, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str] | None:
        """Run `argv` in the repo (or `cwd`), with this context's env or `env`; None when the program is missing or times out.

        A question about the repo (no `cwd`) is asked once per run, by argv and env, and the answer, a miss included, is kept in
        `memo`: the audit changes nothing in the repo, so it cannot change under a cached answer. A process start costs ~20 ms
        under a file scanner. A run in another `cwd` (a clone, a sandbox the audit builds and changes) is never cached; `run_fresh`
        is the same without the cache.
        """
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
        """`run` without the cache: a command whose answer changes during the run (a clone, a load reading)."""
        reads.everything()
        timeout = max(timeout, float(self.env.get("BLUEPRINT_TIMEOUT", timeout)))
        env = {**without_git_location(env or self.env), **mise_tool.NO_AUTO_INSTALL}
        exe = shutil.which(argv[0], path=env.get("PATH"))
        if exe is None:
            return None
        try:
            return subprocess.run(  # lossy-ok: display: the captured text of a child process is shown, never stored
                [exe, *argv[1:]],
                cwd=cwd or self.repo,
                env=env,
                capture_output=True,
                text=True,
                errors="replace",  # a tool's output (a binary blob, a non-UTF-8 log) never crashes a check
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self.timeouts.append((argv, timeout))
            return None

    def not_a_repository(self) -> Finding:
        """Explain a failed repository probe, preserving any git timeout."""
        for argv, seconds in reversed(self.timeouts):
            if argv[0] == "git":
                return not_checked(f"timed out after {seconds:g}s running `{' '.join(argv)}` (machine under load? raise BLUEPRINT_TIMEOUT)")
        return not_checked("not a git repository")

    def listing(self) -> listing_mod.FileListing | None:
        """Every file git knows or would add, from one `git ls-files` per run (tracked, untracked, modes); None outside a repository.

        A check filters this in Python instead of asking git its own variant: ~30 ms a start, about eight variants an audit.
        """
        reads.everything()  # a cached listing still means this check read the whole tree
        key = "listing"
        if key not in self.memo:
            self.memo[key] = listed_once(self.repo, self._ask_listing)
        found = self.memo[key]
        return found if isinstance(found, listing_mod.FileListing) else None

    def _ask_listing(self) -> listing_mod.FileListing | None:
        out = self.git(*listing_mod.LS_FILES)
        return None if out is None else listing_mod.parse(out)

    def git(self, *args: str) -> str | None:
        """stdout of a read-only git command, or None when it failed. Asked once per run: the repo does not change while a run reads it."""
        reads.everything()
        key = f"git:{args}"
        if key not in self.memo:
            done = self.run("git", *args)
            self.memo[key] = done.stdout if done is not None and done.returncode == 0 else None
        found = self.memo[key]
        return found if isinstance(found, str) else None


@dataclass(frozen=True)
class Sub:
    """One row a multi-row check emits: its own concern label, id and statement."""

    concern: str
    id: str
    statement: str
    finding: Finding
