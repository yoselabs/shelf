#!/usr/bin/env python3
"""Bump blueprint's version, emit its inventory, and verify committed inventory freshness before tagging.

`bump X.Y.Z` edits `pyproject.toml` (`version`), `catalog/blueprint.toml` (`release`) and collects changes/*.md into CHANGELOG.md,
then runs `uv lock`, exports the advertised tool versions from it
(`tools/tool_versions`), runs the catalog projection (`uv run python tools/catalog/catalog.py`) and emits the packaged release inventory.
It commits nothing.
`emit` regenerates only the packaged inventory, validating removals against its previous contents.
`check X.Y.Z` is read-only: it verifies everything `tag` will demand (and the CHANGELOG heading, the catalog release string, no existing
tag locally or on origin) and prints EVERY failure with the command that fixes it; exit 1 when any. Run it before the release PR is opened
and again on the merge commit, so a package that moved after `emit` is found while it is still one commit to fix.
`tag X.Y.Z` cuts the annotated tag `blueprint-vX.Y.Z` on HEAD, only when HEAD declares that version and no version file has an uncommitted
change, the committed inventory matches that commit's manifests and policy, and a green replay record exists for HEAD
(`tools/consumer_replay/consumer_replay.py`, owner ruling 2026-12-22). A trial may be reused for identical installed content and
configuration,
unchanged consumer commits and a green upgrade without verification. It never pushes. Its refusals name the fix command.
Run through `uv run python -I` to use the workspace Blueprint engine.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint.release_inventory import Inventory, build_inventory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "consumer_replay"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import consumer_replay
from gate_runner_python.graph import member_paths, package_path, repository, workspace_root

from tools.changelog import changelog
from tools.release_blueprint import inventory_check
from tools.workspace import revision_members, revision_package

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

SHELF = repository(Path(__file__).resolve().parents[2])
PYPROJECT = "pyproject.toml"
CATALOG_ENTRY = "catalog/blueprint.toml"
CHANGELOG = "CHANGELOG.md"
INVENTORY = "src/blueprint/data/release_inventory.json"
TOOL_VERSIONS = "src/blueprint/tool_versions.toml"
POLICY = "src/blueprint/shelf_sources.toml"
SEMVER = re.compile(r"\d+\.\d+\.\d+")
TIMEOUT = 600.0


def blueprint_file(repo: Path, relative: str) -> Path:
    return package_path(repo, "blueprint") / relative


def version_files(repo: Path) -> list[str]:
    return [
        *(blueprint_file(repo, p).relative_to(repo).as_posix() for p in (PYPROJECT, CHANGELOG, INVENTORY, TOOL_VERSIONS)),
        blueprint_file(repo, "changes").relative_to(repo).as_posix(),
        CATALOG_ENTRY,
        "catalog/README.md",
        (workspace_root(repo) / "uv.lock").relative_to(repo).as_posix(),
    ]


def revision_file(repo: Path, rev: str, relative: str) -> str:
    return f"{revision_package(repo, rev, 'blueprint', git)}/{relative}"


class ReleaseProblem(Exception):  # noqa: N818
    pass


EMIT_CMD = "uv run python -I tools/release_blueprint/release_blueprint.py emit"
RUN = "uv run python -I tools/release_blueprint/release_blueprint.py"


def parse(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def run(argv: list[str], cwd: Path) -> None:
    subprocess.run(argv, cwd=cwd, check=True, timeout=TIMEOUT)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repository(repo), capture_output=True, text=True, check=False, timeout=TIMEOUT)
    if done.returncode:
        sys.exit(f"release-blueprint: git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def declared(text: str) -> str:
    version = tomllib.loads(text)["project"]["version"]
    return str(version)


def emit_inventory(repo: Path) -> None:
    repo = repository(repo)
    inventory = build_inventory(
        {path.relative_to(repo).as_posix(): path.read_text(encoding="utf-8") for path in _manifest_paths(repo)},
        {},
        removal_map=(blueprint_file(repo, POLICY)).read_text(encoding="utf-8"),
    )
    destination = blueprint_file(repo, INVENTORY)
    problems = inventory.policy.problems({package.name for package in inventory.packages})
    if destination.exists():
        try:
            previous = Inventory.from_json(destination.read_text(encoding="utf-8"))
        except (TypeError, ValueError) as error:
            sys.stderr.write(f"release-blueprint: previous inventory unreadable: {error}; removal check skipped\n")
        else:
            problems = inventory.removal_problems(previous)
    if problems:
        sys.exit("release-blueprint: invalid release inventory:\n" + "\n".join(problems))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(inventory.to_json() + "\n", encoding="utf-8")


def _manifest_paths(repo: Path) -> list[Path]:
    probe = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"], cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT
    )
    if probe.returncode == 0 and probe.stdout.strip() == "true":
        tracked = set(git(repo, "ls-files", "-z").split("\0"))
        return [
            repo / directory / "pyproject.toml" for directory in member_paths(repo).values() if f"{directory}/pyproject.toml" in tracked
        ]
    if "not a git repository" not in probe.stderr:
        sys.exit(f"release-blueprint: cannot enumerate tracked manifests: {probe.stderr.strip() or probe.stdout.strip()}")
    return [repo / directory / "pyproject.toml" for directory in member_paths(repo).values()]


def bump(repo: Path, version: str, run: Callable[[list[str], Path], None] = run) -> None:
    repo = repository(repo)
    if not SEMVER.fullmatch(version):
        sys.exit(f"release-blueprint: {version!r} is not X.Y.Z")
    pyproject = blueprint_file(repo, PYPROJECT)
    current = declared(pyproject.read_text(encoding="utf-8"))
    if parse(version) <= parse(current):
        sys.exit(f"release-blueprint: {version} is not newer than the current {current}")
    changelog.collect(pyproject.parent, version)
    pyproject.write_text(
        re.sub(r'^version = "[^"]+"', f'version = "{version}"', pyproject.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE),
        encoding="utf-8",
    )
    entry = repo / CATALOG_ENTRY
    entry.write_text(
        re.sub(r'^release = "[^"]+"', f'release = "blueprint-v{version}"', entry.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE),
        encoding="utf-8",
    )
    run(["uv", "lock"], workspace_root(repo))
    run(["python3", "-I", "tools/tool_versions/tool_versions.py"], workspace_root(repo))
    run(["uv", "run", "python", "tools/catalog/catalog.py"], workspace_root(repo))
    emit_inventory(repo)


def _release_inventory_delta(recorded: Inventory, current: Inventory) -> str:
    before = {row.name: asdict(row) for row in recorded.packages}
    after = {row.name: asdict(row) for row in current.packages}
    changes: list[str] = []
    for name in sorted(before.keys() | after.keys()):
        if name not in before:
            changes.append(f"{name}: added")
        elif name not in after:
            changes.append(f"{name}: removed")
        elif before[name] != after[name]:
            fields = [key for key in before[name] if before[name][key] != after[name][key]]
            changes.append(f"{name}: changed {', '.join(fields)}")
    if recorded.policy != current.policy:
        changes.append("release policy: changed")
    return "\n".join(changes)


def _verify_release_inventory(repo: Path, commit: str) -> None:
    paths = [f"{directory}/pyproject.toml" for directory in revision_members(repo, commit, git).values()]
    manifests = {path: git(repo, "show", f"{commit}:{path}") for path in paths if PurePosixPath(path).name == "pyproject.toml"}
    try:
        recorded, current = inventory_check.inventories(
            manifests,
            git(repo, "show", f"{commit}:{revision_file(repo, commit, POLICY)}"),
            git(repo, "show", f"{commit}:{revision_file(repo, commit, INVENTORY)}"),
        )
    except (TypeError, ValueError) as error:
        msg = f"release-blueprint: committed release inventory unreadable: {error}; fix: `{EMIT_CMD}`, commit the result"
        raise ReleaseProblem(msg) from error
    if recorded != current:
        msg = (
            "release-blueprint: committed release inventory is stale:\n"
            + _release_inventory_delta(recorded, current)
            + f"\nfix: `{EMIT_CMD}`, commit the result, then retry."
        )
        raise ReleaseProblem(msg)


def _verify_head_declares(repo: Path, commit: str, version: str) -> None:
    at_head = declared(git(repo, "show", f"{commit}:{revision_file(repo, commit, PYPROJECT)}"))
    if at_head != version:
        msg = f"release-blueprint: HEAD declares blueprint {at_head}, not {version}; fix: `{RUN} bump {version}`, commit it"
        raise ReleaseProblem(msg)


def _verify_committed(repo: Path) -> None:
    dirty = git(repo, "status", "--porcelain", "--", *version_files(repo)).strip()
    if dirty:
        files = " ".join(version_files(repo))
        msg = f"release-blueprint: version files have uncommitted changes; fix: `git add -A -- {files}` and commit:\n{dirty}"
        raise ReleaseProblem(msg)


def _verify_changelog(repo: Path, commit: str, version: str) -> None:
    text = git(repo, "show", f"{commit}:{revision_file(repo, commit, CHANGELOG)}")
    try:
        changelog.validate(text)
    except ValueError as error:
        raise ReleaseProblem(str(error)) from error
    directory = revision_file(repo, commit, "changes")
    if any(
        path.startswith(directory + "/") and path.endswith(".md") for path in git(repo, "ls-tree", "-r", "--name-only", commit).splitlines()
    ):
        msg = "release-blueprint: uncollected changes/*.md; collect the fragments before tagging"
        raise ReleaseProblem(msg)
    if not re.search(rf"^## {re.escape(version)}[ \t]*$", text, re.MULTILINE):
        msg = f"release-blueprint: {CHANGELOG} has no `## {version}` heading; fix: `{RUN} bump {version}`, commit it"
        raise ReleaseProblem(msg)


def _verify_catalog(repo: Path, commit: str, version: str) -> None:
    entry = tomllib.loads(git(repo, "show", f"{commit}:{CATALOG_ENTRY}"))
    if entry.get("release") != f"blueprint-v{version}":
        found = entry.get("release")
        msg = f"release-blueprint: {CATALOG_ENTRY} says release {found!r}, not 'blueprint-v{version}'; fix: `{RUN} bump {version}`"
        raise ReleaseProblem(msg)


def _verify_replay(repo: Path, commit: str) -> None:
    if message := consumer_replay.record_problem(repo, commit):
        raise ReleaseProblem(message)


def _verify_tag_absent(repo: Path, version: str) -> None:
    name = f"blueprint-v{version}"
    if git(repo, "tag", "--list", name).strip():
        msg = f"release-blueprint: tag {name} already exists locally; never moved: release the next version, or `git push origin {name}`"
        raise ReleaseProblem(msg)
    asked = subprocess.run(
        ["git", "ls-remote", "--tags", "--refs", "origin", name], cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT
    )
    if asked.returncode:
        msg = f"release-blueprint: cannot ask origin whether {name} exists ({asked.stderr.strip()}); fix: restore `origin`, then retry"
        raise ReleaseProblem(msg)
    if asked.stdout.strip():
        msg = f"release-blueprint: tag {name} already exists on origin; a tag is never moved or deleted: release the next version"
        raise ReleaseProblem(msg)


def check(repo: Path, version: str) -> list[str]:
    repo = repository(repo)
    commit = git(repo, "rev-parse", "HEAD").strip()
    steps: list[Callable[[], None]] = [
        lambda: _verify_head_declares(repo, commit, version),
        lambda: _verify_committed(repo),
        lambda: _verify_release_inventory(repo, commit),
        lambda: _verify_changelog(repo, commit, version),
        lambda: _verify_catalog(repo, commit, version),
        lambda: _verify_tag_absent(repo, version),
    ]
    found: list[str] = []
    for step in steps:
        try:
            step()
        except ReleaseProblem as problem:
            found.append(str(problem))
    return found


def tag(repo: Path, version: str) -> None:
    repo = repository(repo)
    commit = git(repo, "rev-parse", "HEAD").strip()
    try:
        _verify_head_declares(repo, commit, version)
        _verify_committed(repo)
        _verify_release_inventory(repo, commit)
        _verify_changelog(repo, commit, version)
        _verify_replay(repo, commit)
    except ReleaseProblem as problem:
        raise SystemExit(str(problem)) from problem.__cause__
    git(repo, "tag", "-a", f"blueprint-v{version}", commit, "-m", f"blueprint {version}")
    sys.stdout.write(f"release-blueprint: tagged blueprint-v{version} on HEAD (not pushed)\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument(
        "verb",
        choices=["bump", "tag", "emit", "check"],
        help="bump: edit version files; emit: refresh inventory only; check: read-only readiness report; tag: verify and cut the tag",
    )
    parser.add_argument("version", nargs="?", help="X.Y.Z (required for bump and tag)")
    parser.add_argument("--repo", type=Path, default=SHELF, help="the shelf checkout (default: this one)")
    args = parser.parse_args(argv)
    if args.verb == "emit":
        if args.version is not None:
            parser.error("emit does not accept a version")
        emit_inventory(args.repo)
    else:
        if args.version is None:
            parser.error(f"{args.verb} requires X.Y.Z")
        if args.verb == "check":
            problems = check(args.repo, args.version)
            for line in problems:
                sys.stderr.write(line + "\n")
            if not problems:
                sys.stdout.write(f"release-blueprint: ready to tag blueprint-v{args.version}\n")
            return 1 if problems else 0
        (bump if args.verb == "bump" else tag)(args.repo, args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
