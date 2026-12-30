#!/usr/bin/env python3
"""Cut the missing release tag of a package, on the commit of origin/main that introduced its version.

A package release is bump, merge, tag. The post-merge hook uses --post-merge on a clean main checkout at freshly fetched origin/main,
tags missing versions on their introducing main commits and pushes only newly created tags. Blueprint and allowed packages are excluded.
Manual tagging prints the push command:

    python3 -I python/tools/tag_package/tag_package.py NAME           the tag of one package
    python3 -I python/tools/tag_package/tag_package.py --all-missing  eligible untagged packages, excluding blueprint

The commit is found, never picked by hand: the oldest commit on the first-parent history of `origin/main` where
`packages/NAME/pyproject.toml` starts declaring the version (the merge commit of the release PR). The annotated tag `NAME-vVERSION` is made
locally and checked the way the tag-only push is (`tag_check --tags`: the commit declares the version the tag names). Manual mode prints
the push, plain `git push origin NAME-vVERSION`. A package already tagged on origin is skipped. A tree with uncommitted tracked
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tag_check"))
import tag_check

from tools.changelog import changelog

SELF = Path(__file__).resolve().relative_to(tag_check.repository(Path(__file__).resolve().parents[2])).as_posix()


def introducing_commit(repo: Path, rev: str, name: str, version: str) -> str | None:
    pattern = rf'^version[[:space:]]*=[[:space:]]*"{re.escape(version)}"'
    listing = tag_check.git(
        repo, "log", "--first-parent", "--reverse", "--format=%H", f"-G{pattern}", rev, "--", ":(glob)**/pyproject.toml"
    )
    for commit in (listing or "").split():
        now = tag_check.versions_at(repo, [(commit, name), (f"{commit}^", name)])
        if now[commit, name] == version and now[f"{commit}^", name] != version:
            return commit
    return None


def missing(found: dict[str, str], tags: set[str], allow: dict[str, object]) -> list[str]:
    return [name for name, version in sorted(found.items()) if f"{name}-v{version}" not in tags and name not in allow]


def cut(repo: Path, name: str, version: str, rev: str, today: date) -> tuple[str, bool]:
    tag = f"{name}-v{version}"
    commit = introducing_commit(repo, rev, name, version)
    if commit is None:
        return f"{name} {version}: no commit on {rev} introduces this version; nothing tagged", False
    if tag_check.versions_at(repo, [(commit, name)])[commit, name] != version:
        return f"{name} {version}: {commit[:12]} does not declare this version; nothing tagged", False
    if problem := _notes_problem(repo, commit, name, version):
        return problem, False
    if tag_check.git(repo, "tag", "-a", tag, commit, "-m", f"{name} {version}") is None:
        return f"{tag}: git could not create the tag on {commit[:12]}", False
    if bad := tag_check.pushed_problems(repo, [tag], {}, today):
        return f"{tag}: the tag-only push check refuses it: {'; '.join(bad)}", False
    return f"{tag}: tagged {commit[:12]} (not pushed): git push origin {tag}", True


def _notes_problem(repo: Path, commit: str, name: str, version: str) -> str | None:
    directory = tag_check.revision_members(repo, commit, tag_check.git)[name]
    paths = tag_check.git(repo, "ls-tree", "-r", "--name-only", commit)
    if paths is None:
        return f"{name}: cannot read release notes on {commit}; nothing tagged"
    text = ""
    if f"{directory}/CHANGELOG.md" in paths.splitlines():
        text = tag_check.git(repo, "show", f"{commit}:{directory}/CHANGELOG.md")
        if text is None:
            return f"{name}: cannot read CHANGELOG.md; nothing tagged"
        try:
            changelog.validate(text)
        except ValueError as error:
            return f"{name}: {error}; nothing tagged"
    pending = any(p.startswith(f"{directory}/changes/") and p.endswith(".md") for p in paths.splitlines())
    if pending and not re.search(rf"^## {re.escape(version)}[ \t]*$", text, re.MULTILINE):
        return f"{name}: uncollected changes/*.md on {commit}; collect notes before merging the version bump; nothing tagged"
    return None


def merged_main(repo: Path) -> tuple[str | None, str]:
    if tag_check.git(repo, "status", "--porcelain", "--untracked-files=no") != "":
        return None, "refused: uncommitted changes; nothing tagged"
    if tag_check.git(repo, "fetch", "--quiet", "--no-tags", "origin", "refs/heads/main:refs/remotes/origin/main") is None:
        return None, "refused: could not fetch origin/main; nothing tagged"
    rev = (tag_check.git(repo, "rev-parse", "--verify", "refs/remotes/origin/main") or "").strip()
    head = (tag_check.git(repo, "rev-parse", "HEAD") or "").strip()
    remote = tag_check.git(repo, "ls-remote", "--exit-code", "origin", "refs/heads/main")
    if not rev or rev != head or remote is None or remote.split() != [rev, "refs/heads/main"]:
        return None, "refused: HEAD is not the current origin/main commit; nothing tagged"
    return rev, ""


def release_allow(repo: Path, rev: str) -> dict[str, object] | None:
    rel = ".config/tag-check/allow.toml"
    listing = tag_check.git(repo, "ls-tree", "-r", "--name-only", rev, "--", rel)
    if listing is None:
        return None
    text = tag_check.git(repo, "show", f"{rev}:{rel}") if listing.strip() else ""
    if text is None:
        return None
    table = tomllib.loads(text)
    path = tag_check.repository(repo) / rel
    local = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {**table.get("allow", {}), **local.get("allow", {})}


def post_merge(repo: Path, today: date) -> list[tuple[str, bool]]:
    if tag_check.git(repo, "symbolic-ref", "--quiet", "HEAD") != "refs/heads/main\n":
        return [("not on main; nothing tagged", True)]
    rev, reason = merged_main(repo)
    if rev is None:
        return [(reason, False)]
    tags, online = tag_check.remote_tags(repo, "origin")
    if not online:
        return [("refused: origin is unreachable; nothing tagged", False)]
    allowed = release_allow(repo, rev)
    if allowed is None:
        return [("refused: could not read the release allowances; nothing tagged", False)]
    listing = tag_check.git(repo, "tag", "--list")
    if listing is None:
        return [("refused: could not inspect local tags; nothing tagged", False)]
    local = set(listing.split())
    out: list[tuple[str, bool]] = []
    found = tag_check.versions(repo, rev)
    for name in missing(found, tags, {**allowed, "blueprint": "owner releases only"}):
        tag = f"{name}-v{found[name]}"
        if tag in local:
            out.append((f"{tag}: exists locally; refused to create or push it automatically", False))
            continue
        message, ok = cut(repo, name, found[name], rev, today)
        if not ok:
            out.append((message, False))
        elif tag_check.git(repo, "push", "--atomic", "origin", f"refs/tags/{tag}:refs/tags/{tag}") is None:
            out.append((f"{tag}: created locally but push failed; inspect before pushing manually", False))
        else:
            out.append((f"{tag}: tagged its introducing main commit and pushed to origin", True))
    return out or [("nothing missing: eligible package versions on origin have their tags", True)]


def run(repo: Path, rev: str, allow: Path, names: Sequence[str], *, today: date) -> list[tuple[str, bool]]:
    remote = rev.removesuffix("/main")
    if tag_check.git(repo, "status", "--porcelain", "--untracked-files=no") != "":
        return [("refused: the tree has uncommitted changes to tracked files; commit or restore them first", False)]
    if tag_check.git(repo, "fetch", "--quiet", "--no-tags", remote, f"refs/heads/main:refs/remotes/{remote}/main") is None:
        return [(f"refused: {remote} is unreachable; could not fetch main", False)]
    tags, from_remote = tag_check.remote_tags(repo, remote)
    if not from_remote:
        return [(f"refused: {remote} is unreachable, so it is not known which tags exist", False)]
    found = tag_check.versions(repo, rev)
    table = tomllib.loads(allow.read_text(encoding="utf-8")) if allow.is_file() else {}
    allowed = release_allow(repo, rev)
    if allowed is None:
        return [("refused: could not read the release allowances; nothing tagged", False)]
    allowed.update(table.get("allow", {}))
    local = set((tag_check.git(repo, "tag", "--list") or "").split())
    out: list[tuple[str, bool]] = []
    for name in list(names) or missing(found, tags, {**allowed, "blueprint": "owner releases only"}):
        if name in allowed:
            out.append((f"refused: {name} is listed in {allow}; nothing tagged", False))
            continue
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
    return out or [("nothing missing: eligible package versions on origin have their tags", True)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("name", nargs="?", help="the package to tag (omit with --all-missing)")
    parser.add_argument("--all-missing", action="store_true", help="eligible untagged packages, excluding blueprint and allowed packages")
    parser.add_argument("--post-merge", action="store_true", help="tag and push eligible releases from a clean, current main checkout")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--rev", default="origin/main", help="the branch whose versions are released")
    parser.add_argument("--allow", type=Path, default=tag_check.ALLOW_FILE)
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="the date allowances are judged on")  # noqa: DTZ011
    args = parser.parse_args(argv)
    if sum((args.all_missing, args.post_merge, args.name is not None)) != 1:
        parser.error("give exactly one of NAME, --all-missing or --post-merge")
    if args.rev != f"{args.remote}/main":
        parser.error("releases must come from the remote's main branch")
    if args.post_merge and args.remote != "origin":
        parser.error("--post-merge releases only from origin/main")
    lines = (
        post_merge(args.repo, args.today)
        if args.post_merge
        else run(args.repo, args.rev, args.allow, [args.name] if args.name else [], today=args.today)
    )
    for line, _ in lines:
        sys.stderr.write(f"tag-package: {line}\n")
    return 0 if all(ok for _, ok in lines) else 1


if __name__ == "__main__":
    sys.exit(main())
