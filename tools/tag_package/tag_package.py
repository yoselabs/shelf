#!/usr/bin/env python3
"""Cut the missing release tag of a package, on the commit of origin/main that introduced its version.

A package release is bump, merge, tag. A merge without its tag leaves `tag-check` red for every later, unrelated push (2026-12-20: any-dev
0.1.0 to 0.3.0 and stream-proc 0.21.0, about 25 minutes). This is the post-merge step for ANY package:

    python3 -I tools/tag_package/tag_package.py NAME           the tag of one package
    python3 -I tools/tag_package/tag_package.py --all-missing  every package `tag-check` lists as untagged

The commit is found, never picked by hand: the oldest commit on the first-parent history of `origin/main` where
`packages/NAME/pyproject.toml` starts declaring the version (the merge commit of the release PR). The annotated tag `NAME-vVERSION` is made
locally and checked the way the tag-only push is (`tag_check --tags`: the commit declares the version the tag names); it is never pushed:
the push is printed, plain `git push origin NAME-vVERSION`. A package already tagged on origin is skipped. A tree with uncommitted tracked
changes refuses. Stdlib only, so it runs as bare `python3 -I`.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tag_check"))  # `python3 -I` leaves the sibling tool's folder off the path
import tag_check

SELF = "tools/tag_package/tag_package.py"


def introducing_commit(repo: Path, rev: str, name: str, version: str) -> str | None:
    """The oldest first-parent commit of `rev` where `packages/<name>/pyproject.toml` begins declaring `version`, or None."""
    pattern = rf'^version[[:space:]]*=[[:space:]]*"{re.escape(version)}"'
    listing = tag_check.git(
        repo, "log", "--first-parent", "--reverse", "--format=%H", f"-G{pattern}", rev, "--", f"packages/{name}/pyproject.toml"
    )
    for commit in (listing or "").split():
        now = tag_check.versions_at(repo, [(commit, name), (f"{commit}^", name)])
        if now[(commit, name)] == version and now[(f"{commit}^", name)] != version:
            return commit
    return None


def missing(found: dict[str, str], tags: set[str], allow: dict[str, object]) -> list[str]:
    """The packages whose current version has no tag on origin and is not allowed to stay untagged."""
    return [name for name, version in sorted(found.items()) if f"{name}-v{version}" not in tags and name not in allow]


def cut(repo: Path, name: str, version: str, rev: str, today: date) -> tuple[str, bool]:
    """Create `<name>-v<version>` on the introducing commit and check it as the tag-only push does: (line to print, succeeded)."""
    tag = f"{name}-v{version}"
    commit = introducing_commit(repo, rev, name, version)
    if commit is None:
        return f"{name} {version}: no commit on {rev} introduces this version; nothing tagged", False
    if tag_check.git(repo, "tag", "-a", tag, commit, "-m", f"{name} {version}") is None:
        return f"{tag}: git could not create the tag on {commit[:12]}", False
    if bad := tag_check.pushed_problems(repo, [tag], {}, today):
        return f"{tag}: the tag-only push check refuses it: {'; '.join(bad)}", False
    return f"{tag}: tagged {commit[:12]} (not pushed): git push origin {tag}", True


def run(repo: Path, remote: str, rev: str, allow: Path, names: Sequence[str], *, today: date) -> list[tuple[str, bool]]:
    """One (line, succeeded) per package considered, or one refusal."""
    if tag_check.git(repo, "status", "--porcelain", "--untracked-files=no") != "":
        return [("refused: the tree has uncommitted changes to tracked files; commit or restore them first", False)]
    tag_check.git(repo, "fetch", "--quiet", remote, rev.removeprefix(f"{remote}/"))  # best effort: a stale ref only finds older state
    if tag_check.git(repo, "rev-parse", "--verify", "--quiet", rev) is None:
        return [(f"refused: {rev} not found", False)]
    tags, from_remote = tag_check.remote_tags(repo, remote)
    if not from_remote:
        return [(f"refused: {remote} is unreachable, so it is not known which tags exist", False)]
    found = tag_check.versions(repo, rev)
    table = tomllib.loads(allow.read_text(encoding="utf-8")) if allow.is_file() else {}
    wanted = list(names) or missing(found, tags, table.get("allow", {}))
    if not wanted:
        return [("nothing missing: every package version on origin has its tag", True)]
    local = set((tag_check.git(repo, "tag", "--list") or "").split())
    out: list[tuple[str, bool]] = []
    for name in wanted:
        if name not in found:
            out.append((f"refused: {name} is not a package on {rev}", False))
            continue
        tag = f"{name}-v{found[name]}"
        if tag in tags:
            out.append((f"{tag}: already on {remote}, skipped", True))
        elif tag in local:
            out.append((f"{tag}: exists locally, skipped; push it: git push {remote} {tag}", True))
        else:
            out.append(cut(repo, name, found[name], rev, today))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("name", nargs="?", help="the package to tag (omit with --all-missing)")
    parser.add_argument("--all-missing", action="store_true", help="every package tag-check lists as untagged")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--rev", default="origin/main", help="the branch whose versions are released")
    parser.add_argument("--allow", type=Path, default=tag_check.ALLOW_FILE)
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="the date allowances are judged on")  # noqa: DTZ011
    args = parser.parse_args(argv)
    if args.all_missing == (args.name is not None):
        parser.error("give a package NAME, or --all-missing, not both and not neither")
    lines = run(args.repo, args.remote, args.rev, args.allow, [args.name] if args.name else [], today=args.today)
    for line, _ in lines:
        sys.stderr.write(f"tag-package: {line}\n")
    return 0 if all(ok for _, ok in lines) else 1


if __name__ == "__main__":
    sys.exit(main())
