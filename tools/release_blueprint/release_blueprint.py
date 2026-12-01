#!/usr/bin/env python3
"""Cut a blueprint release's version files in one command, and refuse a tag until the version commit exists.

`bump X.Y.Z` edits `packages/blueprint/pyproject.toml` (`version`), `catalog/blueprint.toml` (`release`) and the CHANGELOG heading
(`## Unreleased` becomes `## X.Y.Z`; absent, the heading is added), then runs `uv lock` and the catalog
projection (`uv run python tools/catalog/catalog.py`), so no derived file is left stale for the pre-push gate to find four minutes in.
It commits nothing.
`tag X.Y.Z` cuts the annotated tag `blueprint-vX.Y.Z` on HEAD, only when HEAD declares that version and no version file has an uncommitted
change; it never pushes. Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

SHELF = Path(__file__).resolve().parents[2]
PYPROJECT = "packages/blueprint/pyproject.toml"
CATALOG_ENTRY = "catalog/blueprint.toml"
CHANGELOG = "packages/blueprint/CHANGELOG.md"
# What a version bump touches or derives: all of it must be committed before the tag.
VERSION_FILES = [PYPROJECT, CATALOG_ENTRY, CHANGELOG, "catalog/README.md", "uv.lock"]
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


def bump(repo: Path, version: str, run: Callable[[list[str], Path], None] = run) -> None:
    """Edit the three version files, then regenerate the lock and the catalog projection."""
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
    run(["uv", "run", "python", "tools/catalog/catalog.py"], repo)


def tag(repo: Path, version: str) -> None:
    """Cut `blueprint-v<version>` on HEAD when the version commit exists; never push."""
    at_head = declared(git(repo, "show", f"HEAD:{PYPROJECT}"))
    if at_head != version:
        sys.exit(f"release-blueprint: HEAD declares blueprint {at_head}, not {version}: commit the version bump first (`bump {version}`)")
    dirty = git(repo, "status", "--porcelain", "--", *VERSION_FILES).strip()
    if dirty:
        sys.exit(f"release-blueprint: version files have uncommitted changes, commit them before the tag:\n{dirty}")
    git(repo, "tag", "-a", f"blueprint-v{version}", "-m", f"blueprint {version}")
    sys.stdout.write(f"release-blueprint: tagged blueprint-v{version} on HEAD (not pushed)\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument(
        "verb", choices=["bump", "tag"], help="bump: edit and regenerate the version files; tag: cut the tag once committed"
    )
    parser.add_argument("version", help="X.Y.Z")
    parser.add_argument("--repo", type=Path, default=SHELF, help="the shelf checkout (default: this one)")
    args = parser.parse_args(argv)
    (bump if args.verb == "bump" else tag)(args.repo, args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
