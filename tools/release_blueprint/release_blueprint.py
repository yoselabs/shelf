#!/usr/bin/env python3
"""Bump blueprint's version, emit its inventory, and verify committed inventory freshness before tagging.

`bump X.Y.Z` edits `packages/blueprint/pyproject.toml` (`version`), `catalog/blueprint.toml` (`release`) and the CHANGELOG heading
(`## Unreleased` becomes `## X.Y.Z`; absent, the heading is added), then runs `uv lock`, exports the advertised tool versions from it
(`tools/tool_versions`), runs the catalog projection (`uv run python tools/catalog/catalog.py`) and emits the packaged release inventory.
It commits nothing.
`emit` regenerates only the packaged inventory, validating removals against its previous contents.
`tag X.Y.Z` cuts the annotated tag `blueprint-vX.Y.Z` on HEAD, only when HEAD declares that version and no version file has an uncommitted
change and the committed inventory matches that commit's manifests and policy; it never pushes.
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

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

SHELF = Path(__file__).resolve().parents[2]
PYPROJECT = "packages/blueprint/pyproject.toml"
CATALOG_ENTRY = "catalog/blueprint.toml"
CHANGELOG = "packages/blueprint/CHANGELOG.md"
INVENTORY = "packages/blueprint/src/blueprint/data/release_inventory.json"
TOOL_VERSIONS = "packages/blueprint/src/blueprint/tool_versions.toml"
POLICY = "packages/blueprint/src/blueprint/shelf_sources.toml"
# What a version bump touches or derives: all of it must be committed before the tag.
VERSION_FILES = [PYPROJECT, CATALOG_ENTRY, CHANGELOG, "catalog/README.md", "uv.lock", INVENTORY, TOOL_VERSIONS]
SEMVER = re.compile(r"\d+\.\d+\.\d+")
TIMEOUT = 600.0  # seconds one command may take: `uv lock` can resolve over the network


def parse(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def run(argv: list[str], cwd: Path) -> None:
    subprocess.run(argv, cwd=cwd, check=True, timeout=TIMEOUT)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    if done.returncode:
        sys.exit(f"release-blueprint: git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def declared(text: str) -> str:
    version = tomllib.loads(text)["project"]["version"]
    return str(version)


def changelog_heading(text: str, version: str) -> str:
    """`## Unreleased` renamed, or `## <version>` added above the newest entry."""
    if re.search(r"^## Unreleased[ \t]*$", text, re.MULTILINE):
        return re.sub(r"^## Unreleased[ \t]*$", f"## {version}", text, count=1, flags=re.MULTILINE)
    head, found, rest = text.partition("\n## ")
    return f"{head}\n## {version}\n\n## {rest}" if found else f"{text.rstrip()}\n\n## {version}\n"


def emit_inventory(repo: Path) -> None:
    """Package deterministic manifest facts; content remains unknown without tracked byte enumeration."""
    inventory = build_inventory(
        {path.relative_to(repo).as_posix(): path.read_text(encoding="utf-8") for path in _manifest_paths(repo)},
        {},
        removal_map=(repo / POLICY).read_text(encoding="utf-8"),
    )
    destination = repo / INVENTORY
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
        return [repo / path for path in git(repo, "ls-files", "-z", "--", ":(glob)packages/*/pyproject.toml").split("\0") if path]
    if "not a git repository" not in probe.stderr:
        sys.exit(f"release-blueprint: cannot enumerate tracked manifests: {probe.stderr.strip() or probe.stdout.strip()}")
    return sorted(repo.glob("packages/*/pyproject.toml"))


def bump(repo: Path, version: str, run: Callable[[list[str], Path], None] = run) -> None:
    """Edit version files, then regenerate the lock, catalog projection and packaged inventory."""
    if not SEMVER.fullmatch(version):
        sys.exit(f"release-blueprint: {version!r} is not X.Y.Z")
    pyproject = repo / PYPROJECT
    current = declared(pyproject.read_text(encoding="utf-8"))
    if parse(version) <= parse(current):
        sys.exit(f"release-blueprint: {version} is not newer than the current {current}")
    pyproject.write_text(
        re.sub(r'^version = "[^"]+"', f'version = "{version}"', pyproject.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE),
        encoding="utf-8",
    )
    entry = repo / CATALOG_ENTRY
    entry.write_text(
        re.sub(r'^release = "[^"]+"', f'release = "blueprint-v{version}"', entry.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE),
        encoding="utf-8",
    )
    log = repo / CHANGELOG
    log.write_text(changelog_heading(log.read_text(encoding="utf-8"), version), encoding="utf-8")
    run(["uv", "lock"], repo)
    run(["python3", "-I", "tools/tool_versions/tool_versions.py"], repo)
    run(["uv", "run", "python", "tools/catalog/catalog.py"], repo)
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
    paths = git(repo, "ls-tree", "-r", "--name-only", commit, "--", "packages").splitlines()
    manifests = {
        path: git(repo, "show", f"{commit}:{path}")
        for path in paths
        if len(PurePosixPath(path).parts) == 3 and PurePosixPath(path).name == "pyproject.toml"
    }
    current = build_inventory(manifests, {}, removal_map=git(repo, "show", f"{commit}:{POLICY}"))
    try:
        recorded = Inventory.from_json(git(repo, "show", f"{commit}:{INVENTORY}"))
    except (TypeError, ValueError) as error:
        msg = f"release-blueprint: committed release inventory unreadable: {error}"
        raise SystemExit(msg) from error
    if recorded != current:
        sys.exit(
            "release-blueprint: committed release inventory is stale:\n"
            + _release_inventory_delta(recorded, current)
            + "\nRegenerate with `uv run python -I tools/release_blueprint/release_blueprint.py emit`, commit the result, then retry tag."
        )


def tag(repo: Path, version: str) -> None:
    """Cut `blueprint-v<version>` on HEAD when the version commit exists; never push."""
    commit = git(repo, "rev-parse", "HEAD").strip()
    at_head = declared(git(repo, "show", f"{commit}:{PYPROJECT}"))
    if at_head != version:
        sys.exit(f"release-blueprint: HEAD declares blueprint {at_head}, not {version}: commit the version bump first (`bump {version}`)")
    dirty = git(repo, "status", "--porcelain", "--", *VERSION_FILES).strip()
    if dirty:
        sys.exit(f"release-blueprint: version files have uncommitted changes, commit them before the tag:\n{dirty}")
    _verify_release_inventory(repo, commit)
    git(repo, "tag", "-a", f"blueprint-v{version}", commit, "-m", f"blueprint {version}")
    sys.stdout.write(f"release-blueprint: tagged blueprint-v{version} on HEAD (not pushed)\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument(
        "verb", choices=["bump", "tag", "emit"], help="bump: edit version files; emit: refresh inventory only; tag: verify and cut the tag"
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
        (bump if args.verb == "bump" else tag)(args.repo, args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
