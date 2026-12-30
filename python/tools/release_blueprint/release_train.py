#!/usr/bin/env python3
"""Release blueprint X.Y.Z and the shelf packages its gate runs, in one command: `just release-blueprint X.Y.Z [--dry-run]`.

In order, stopping at the first red: the branch can be released (not main, clean, holds origin/main, tag free); every package the gate
runs (blueprint, gate-runner, gate-runner-python and their workspace dependencies) whose code differs from its version tag gets the next
minor version (`--package NAME=X.Y.Z` picks another), and floors between the released ones are raised to it; one release commit;
corpus_diff, consumer_smoke, `just check-all` (or a previous guard plus cheap version checks for release-only changes), and
consumer_replay on a2kay (an original green trial may be reused after a green upgrade and unchanged consumer commits); `check`; then
annotated tags on that commit.
It never pushes. The tags are pushed before the branch is merged, so main never declares an untagged version, and a red guard leaves
main untouched. Rerun after a fix: a version that has no tag yet is not bumped again.

A repository row corpus_diff reports as newly failing stops the run until `--accept-moves DIGEST` names the list that was read.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tag_check"))
import stream_proc
import tag_check
from gate_runner_python.graph import member_paths, package_path, repository, workspace_root

import release_blueprint as rb
from tools.release_blueprint import suite_reuse
from tools.workspace import revision_members

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    Run = Callable[[list[str], Path, Path], int]

ROOTS = ("blueprint", "gate-runner", "gate-runner-python")
LOGS = ".blueprint-replay"
STEP_TIMEOUT = 14400.0
REPLAY_TIMEOUT = 12 * STEP_TIMEOUT
QUERY_TIMEOUT = 300.0
TAIL_LINES = 20
_NAME = re.compile(r"[A-Za-z0-9._-]+")
GUARDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("corpus-diff", ("python3", "-I", "tools/corpus_diff/corpus_diff.py")),
    ("consumer-smoke", ("python3", "-I", "tools/consumer_smoke/consumer_smoke.py")),
    ("check-all", tuple(suite_reuse.CHECK_ALL)),
    ("replay", ("python3", "-I", "tools/consumer_replay/consumer_replay.py", "--ref", "HEAD", "--consumer", "a2kay")),
)


class ReleaseStopError(Exception):
    pass


@dataclass(frozen=True)
class Package:
    version: str
    dependencies: tuple[str, ...]


@dataclass(frozen=True)
class Plan:
    bumps: dict[str, tuple[str, str]]
    floors: list[tuple[str, str, str]]
    tags: list[str]


@dataclass(frozen=True)
class Release:
    repo: Path
    remote: str
    version: str
    run: Run

    @property
    def tag(self) -> str:
        return f"blueprint-v{self.version}"


def run_step(argv: list[str], cwd: Path, log: Path) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as kept:
        said = threading.Lock()

        def hear(text: str) -> None:
            with said:
                kept.write(text)
                sys.stdout.write(text)
                sys.stdout.flush()

        limit = REPLAY_TIMEOUT if dict(GUARDS)["replay"] == tuple(argv) else STEP_TIMEOUT
        done = stream_proc.run(
            argv,
            cwd=cwd,
            env={**os.environ, "GATE_BACKGROUND": "1", "GATE_TEST_PRIORITY": "1", "GATE_TEST_BUDGET": "strict"},
            on_stdout=hear,
            on_stderr=hear,
            timeout=limit,
        )
    if done.timed_out:
        return 124
    return done.returncode if done.returncode is not None else 128 + (done.signal or 0)


def _holds(repo: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False, timeout=QUERY_TIMEOUT).returncode == 0


def _packages(repo: Path) -> dict[str, Package]:
    found: dict[str, Package] = {}
    for directory in member_paths(repo).values():
        path = repo / directory / "pyproject.toml"
        project = tomllib.loads(path.read_text(encoding="utf-8"))["project"]
        extras = [dep for group in project.get("optional-dependencies", {}).values() for dep in group]
        found[path.parent.name] = Package(project["version"], (*project.get("dependencies", []), *extras))
    return found


def _needed(dependency: str) -> str:
    matched = _NAME.match(dependency)
    return matched[0] if matched else ""


def _closure(packages: Mapping[str, Package]) -> list[str]:
    seen: set[str] = set()
    todo = [name for name in ROOTS if name in packages]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += [_needed(dep) for dep in packages[name].dependencies if _needed(dep) in packages]
    return sorted(seen)


def _blobs(repo: Path, specs: Sequence[str]) -> list[bytes | None]:
    done = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=repo,
        input="".join(f"{spec}\n" for spec in specs).encode(),
        capture_output=True,
        check=True,
        timeout=QUERY_TIMEOUT,
    )
    out: list[bytes | None] = []
    at = 0
    for _ in specs:
        end = done.stdout.index(b"\n", at)
        header = done.stdout[at:end].split()
        at = end + 1
        match header:
            case [_, b"blob", length]:
                out.append(done.stdout[at : at + int(length)])
                at += int(length) + 1
            case _:
                out.append(None)
    return out


def _program(path: str, data: bytes) -> object:
    if path.endswith("pyproject.toml"):
        parsed = tomllib.loads(data.decode("utf-8"))
        return parsed.get("project"), parsed.get("build-system")
    if not path.endswith(".py"):
        return data
    tree = ast.parse(data)
    for node in ast.walk(tree):
        body: list[ast.stmt] | ast.expr | None = getattr(node, "body", None)
        if isinstance(body, list):
            body[:] = [statement for statement in body if not _does_nothing(statement)]
    return ast.dump(tree)


def _does_nothing(statement: ast.stmt) -> bool:
    if isinstance(statement, ast.Pass):
        return True
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


def _code_moved(repo: Path, name: str, tag: str) -> bool:
    directories = {directory for rev in (tag, "HEAD") if (directory := revision_members(repo, rev, rb.git).get(name)) is not None}
    shipped = tuple(f"{directory}/{part}" for directory in sorted(directories) for part in ("src", "pyproject.toml"))
    paths = rb.git(repo, "diff", "--name-only", "--no-renames", tag, "HEAD", "--", *shipped).splitlines()
    blobs = _blobs(repo, [f"{rev}:{path}" for path in paths for rev in (tag, "HEAD")])
    return any(
        before is None or after is None or _program(path, before) != _program(path, after)
        for path, before, after in zip(paths, blobs[::2], blobs[1::2], strict=True)
    )


def _next_minor(version: str) -> str:
    major, minor, _ = rb.parse(version)
    return f"{major}.{minor + 1}.0"


def plan(release: Release, chosen: Mapping[str, str]) -> Plan:
    repo = release.repo
    packages = _packages(repo)
    released, from_remote = tag_check.remote_tags(repo, release.remote)
    if not from_remote:
        msg = f"{release.remote} is unreachable, so it is not known which tags exist"
        raise ReleaseStopError(msg)
    current_blueprint = packages["blueprint"].version
    if rb.parse(release.version) < rb.parse(current_blueprint):
        msg = f"{release.version} is older than blueprint's current {current_blueprint}"
        raise ReleaseStopError(msg)
    bumps: dict[str, tuple[str, str]] = {}
    pending: dict[str, str] = {}
    for name in _closure(packages):
        if name == "blueprint":
            continue
        current = packages[name].version
        tag = f"{name}-v{current}"
        if tag not in released:
            pending[name] = current
        elif _code_moved(repo, name, f"refs/tags/{tag}"):
            after = chosen.get(name) or _next_minor(current)
            if not rb.SEMVER.fullmatch(after) or rb.parse(after) <= rb.parse(current) or f"{name}-v{after}" in released:
                msg = f"--package {name}={after}: not a new version after {current}"
                raise ReleaseStopError(msg)
            bumps[name] = (current, after)
            pending[name] = after
    if unused := sorted(name for name, after in chosen.items() if name not in bumps and pending.get(name) != after):
        msg = f"--package {', '.join(unused)}: nothing to bump there"
        raise ReleaseStopError(msg)
    pending["blueprint"] = release.version
    floors = [
        (name, _needed(dep), bumps[_needed(dep)][1])
        for name in sorted(bumps.keys() | {"blueprint"})
        for dep in packages[name].dependencies
        if _needed(dep) in bumps
    ]
    return Plan(bumps, floors, sorted(f"{name}-v{after}" for name, after in pending.items()))


def _blockers(release: Release) -> list[str]:
    repo, remote = release.repo, release.remote
    found: list[str] = []
    branch = rb.git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch in {"HEAD", "main"}:
        found.append(f"release from a branch of its own, not {branch}: `git switch -c release/{release.tag}`")
    if rb.git(repo, "status", "--porcelain").strip():
        found.append("the tree is not clean: commit or remove the changes first")
    if not _holds(repo, "merge-base", "--is-ancestor", f"{remote}/main", "HEAD"):
        found.append(f"HEAD does not hold {remote}/main: `git merge {remote}/main`, so the tagged tree is the merged one")
    return found


def _rewrite(path: Path, pattern: str, replacement: str, *, every: bool = False) -> None:
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        path.write_text(re.sub(pattern, replacement, text, count=0 if every else 1, flags=re.MULTILINE), encoding="utf-8")


def _apply(repo: Path, found: Plan) -> None:
    for name, (_, after) in found.bumps.items():
        _rewrite(package_path(repo, name) / "pyproject.toml", r'^version = "[^"]+"', f'version = "{after}"')
        _rewrite(repo / "catalog" / f"{name}.toml", r'^release = "[^"]+"', f'release = "{name}-v{after}"')
        _rewrite(package_path(repo, name) / "CHANGELOG.md", r"^## Unreleased[ \t]*$", f"## {after}")
        _rewrite(package_path(repo, name) / "CHANGELOG.md", r"^- unreleased:", f"- {after}:", every=True)
    for name, dependency, floor in found.floors:
        _rewrite(package_path(repo, name) / "pyproject.toml", rf'("{re.escape(dependency)}(?:\[[^\]]*\])?>=)[0-9.]+', rf"\g<1>{floor}")


def _commit(release: Release, found: Plan) -> None:
    repo = release.repo

    def command(argv: list[str], cwd: Path) -> None:
        log = repo / LOGS / "release-bump.log"
        if release.run(argv, cwd, log):
            msg = f"bump: `{' '.join(argv)}` failed, log {log}; `git status` shows what was edited"
            raise ReleaseStopError(msg)

    _apply(repo, found)
    if rb.declared((rb.blueprint_file(repo, rb.PYPROJECT)).read_text(encoding="utf-8")) != release.version:
        rb.bump(repo, release.version, run=command)
    else:
        if found.bumps:
            command(["uv", "lock"], workspace_root(repo))
            command(["uv", "run", "python", "tools/catalog/catalog.py"], workspace_root(repo))
        rb.emit_inventory(repo)
    if rb.git(repo, "status", "--porcelain").strip():
        rb.git(repo, "add", "-A")
        rb.git(repo, "commit", "-q", "-m", f"release(blueprint): {release.version}")


def _new_failures(output: str) -> tuple[list[str], list[str]]:
    moved: list[str] = []
    unjudged: list[str] = []
    repo = ""
    for line in output.splitlines():
        if line.startswith("  "):
            if line.endswith("-> failing"):
                moved.append(f"{repo}: {line.strip()}")
            continue
        repo = line.split(":", 1)[0]
        if "not judged" in line:
            unjudged.append(line)
    return moved, unjudged


def _judge_corpus(output: str, accepted: str | None) -> None:
    moved, unjudged = _new_failures(output)
    if unjudged:
        msg = "corpus-diff: " + "; ".join(unjudged)
        raise ReleaseStopError(msg)
    digest = hashlib.sha256("\n".join(sorted(moved)).encode()).hexdigest()[:12]
    if moved and accepted != digest:
        listed = "\n".join(f"  {line}" for line in moved)
        fix = f"fix each false positive, name the real ones in the CHANGELOG, then rerun with --accept-moves {digest}"
        msg = f"corpus-diff: rows that now fail:\n{listed}\n{fix}"
        raise ReleaseStopError(msg)


def run_guard(release: Release, name: str, argv: list[str], accepted: str | None) -> None:
    log = release.repo / LOGS / f"release-{name}.log"
    sys.stdout.write(f"release: {name} ... (log {log})\n")
    sys.stdout.flush()
    start = time.monotonic()
    cwd = release.repo if name == "check-all" else workspace_root(release.repo)
    code = release.run(argv, cwd, log)
    output = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""  # lossy-ok: display
    if code:
        tail = "\n".join(output.splitlines()[-TAIL_LINES:])
        msg = f"{name}: exit {code}, log {log}\n{tail}"
        raise ReleaseStopError(msg)
    if name == "corpus-diff":
        _judge_corpus(output, accepted)
    sys.stdout.write(f"release: ok {name} ({time.monotonic() - start:.0f}s)\n")


def _guard(release: Release, name: str, argv: list[str], accepted: str | None) -> None:
    if name == "check-all":
        suite_reuse.run(release.repo, release.tag, lambda step, command: run_guard(release, step, command, accepted))
    else:
        run_guard(release, name, argv, accepted)


def _check(release: Release) -> None:
    if problems := rb.check(release.repo, release.version):
        msg = "check: " + "\n".join(problems)
        raise ReleaseStopError(msg)


def _commit_of(repo: Path, rev: str) -> str:
    return rb.git(repo, "rev-parse", f"{rev}^{{commit}}").strip()


def _tag(release: Release, found: Plan) -> None:
    repo = release.repo
    _check(release)
    released, _ = tag_check.remote_tags(repo, release.remote)
    local = set(rb.git(repo, "tag", "--list").split())
    head = _commit_of(repo, "HEAD")
    companions = [tag for tag in found.tags if tag != release.tag]
    for tag in companions:
        if tag in released or (tag in local and _commit_of(repo, tag) != head):
            msg = f"tag: {tag} already exists on another commit or on {release.remote}; a tag is never moved"
            raise ReleaseStopError(msg)
    for tag in companions:
        name, _, version = tag.rpartition("-v")
        if tag_check.versions_at(repo, [(head, name)])[head, name] != version:
            msg = f"tag: HEAD does not declare {name} {version}"
            raise ReleaseStopError(msg)
    rb.tag(repo, release.version)
    for tag in companions:
        if tag not in local:
            rb.git(repo, "tag", "-a", tag, head, "-m", tag.replace("-v", " "))
    if bad := tag_check.pushed_problems(repo, found.tags, {}, datetime.now(UTC).date()):
        msg = "tag: " + "; ".join(bad)
        raise ReleaseStopError(msg)


def _pushes(release: Release, tags: Sequence[str]) -> str:
    branch = rb.git(release.repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    return (
        "release: nothing was pushed. In this order:\n"
        f"  git push {release.remote} {' '.join(tags)}\n"
        f"  git push -u {release.remote} {branch}\n"
        "then open the PR and merge it with a merge commit.\n"
    )


def _describe(release: Release, found: Plan) -> str:
    lines = [f"bump {name} {before} -> {after}" for name, (before, after) in sorted(found.bumps.items())]
    lines.append(f"bump blueprint -> {release.version}")
    lines += [f"floor {name}: {dependency}>={floor}" for name, dependency, floor in found.floors]
    lines.append(f"commit release(blueprint): {release.version}")
    lines += [f"guard {name}: {' '.join(argv)}" for name, argv in GUARDS]
    lines += [f"tag {tag}" for tag in found.tags]
    return "".join(f"release: {line}\n" for line in lines)


def _already_tagged(release: Release) -> bool:
    repo = release.repo
    released, _ = tag_check.remote_tags(repo, release.remote)
    if release.tag in released:
        msg = f"{release.tag} is already on {release.remote}: release the next version"
        raise ReleaseStopError(msg)
    if not rb.git(repo, "tag", "--list", release.tag).strip():
        return False
    if _commit_of(repo, release.tag) != _commit_of(repo, "HEAD"):
        msg = f"{release.tag} exists on another commit; a tag is never moved: release the next version"
        raise ReleaseStopError(msg)
    made = [tag for tag in rb.git(repo, "tag", "--points-at", "HEAD").split() if tag not in released]
    sys.stdout.write(_pushes(release, sorted(made)))
    return True


def _go(release: Release, chosen: Mapping[str, str], accepted: str | None, *, dry_run: bool) -> int:
    if not dry_run:
        rb.git(release.repo, "fetch", "--quiet", release.remote, "main")
    if _already_tagged(release):
        return 0
    blockers = _blockers(release)
    if blockers and not dry_run:
        raise ReleaseStopError("; ".join(blockers))
    found = plan(release, chosen)
    if dry_run:
        sys.stdout.write("release: dry run, nothing is changed\n" + _describe(release, found))
        sys.stdout.writelines(f"release: BLOCKED {blocker}\n" for blocker in blockers)
        return 1 if blockers else 0
    _commit(release, found)
    _check(release)
    for name, argv in GUARDS:
        _guard(release, name, list(argv), accepted)
    _tag(release, found)
    sys.stdout.write("".join(f"release: tagged {tag}\n" for tag in found.tags) + _pushes(release, found.tags))
    return 0


def main(argv: Sequence[str] | None = None, *, run: Run = run_step) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("version", help="blueprint's X.Y.Z")
    parser.add_argument("--dry-run", action="store_true", help="print the plan and what blocks it; change nothing, run no guard")
    parser.add_argument("--package", action="append", default=[], metavar="NAME=X.Y.Z", help="a companion's version (default: next minor)")
    parser.add_argument("--accept-moves", metavar="DIGEST", help="the newly failing corpus rows that were read")
    parser.add_argument("--repo", type=Path, default=rb.SHELF)
    parser.add_argument("--remote", default="origin")
    args = parser.parse_args(argv)
    if not rb.SEMVER.fullmatch(args.version):
        parser.error(f"{args.version!r} is not X.Y.Z")
    chosen = {name: version for name, _, version in (pair.partition("=") for pair in args.package)}
    release = Release(repository(args.repo), args.remote, args.version, run)
    try:
        return _go(release, chosen, args.accept_moves, dry_run=args.dry_run)
    except ReleaseStopError as red:
        sys.stdout.write(f"release: RED {red}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
