#!/usr/bin/env python3
"""Every package version on the released branch has its tag: `<name>-v<version>` on origin.

A version bump merged to main with no tag is an unreleased package that reads as released (anyllm 0.8.0 sat so, 2026-11-09). The catalog
test only compares the `release` string with pyproject; this is the check that the tag exists. It runs before every push and reads
`origin/main` (fetched best effort), not the branch being pushed: a release is bump, merge, then tag, so a feature branch cannot be
tagged yet, but main with an untagged version blocks the next push until the tag is made or the package is explicitly allowed.

A tag must also hold what its name says: `<name>-v<version>` points at a commit whose `packages/<name>/pyproject.toml` says that version
(`blueprint-v0.14.0` was cut on a commit that still said 0.13.2). A tag already cut wrongly is never deleted or moved; it is listed under
`[mismatched-tag]` with its reason.

`.config/tag-check/allow.toml` lists packages allowed to stay untagged, each with a reason. An entry for a package that is tagged, gone, or
not a package fails too, so the list never outlives the need. Tags come from `git ls-remote --tags origin`; offline, local tags are used and
that is said. Stdlib only, so it runs as bare `python3 -I`.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "exemption"))  # `python3 -I` leaves the shared module's folder off the path
from exemption import lapsed, reason_of

ALLOW_FILE = Path(__file__).resolve().parents[2] / ".config" / "tag-check" / "allow.toml"
GIT_TIMEOUT = 60.0  # seconds one git call may take: `ls-remote` on a dead network must not hang a push


def git(repo: Path, *args: str) -> str | None:
    """What git prints, or None when it fails."""
    try:
        done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None
    return done.stdout if done.returncode == 0 else None


def versions(repo: Path, rev: str) -> dict[str, str]:
    """{package: version} of every `packages/*/pyproject.toml` at `rev`."""
    listing = git(repo, "ls-tree", "--name-only", rev, "packages/") or ""
    names = [path.removeprefix("packages/") for path in listing.splitlines()]
    read = versions_at(repo, [(rev, name) for name in names])
    return {name: version for name in names if (version := read[(rev, name)]) is not None}


def remote_tags(repo: Path, remote: str) -> tuple[set[str], bool]:
    """(tags, from_remote). Falls back to the local tags when the remote cannot be asked."""
    remote_listing = git(repo, "ls-remote", "--tags", "--refs", remote)
    if remote_listing is not None:
        return {line.split("refs/tags/", 1)[1] for line in remote_listing.splitlines() if "refs/tags/" in line}, True
    return set((git(repo, "tag", "--list") or "").split()), False


def problems(found: dict[str, str], tags: set[str], allow: dict[str, object], today: date) -> list[str]:
    """The lines to print: untagged packages not allowed, and allowance entries that no longer mean anything or ran out."""
    out = [
        f"{name} {version}: no tag {name}-v{version}; fix: `python3 -I tools/tag_package/tag_package.py {name}` then "
        f"`git push origin {name}-v{version}` (or `--all-missing` for every package), or allow it in {ALLOW_FILE.name} with a reason"
        for name, version in sorted(found.items())
        if f"{name}-v{version}" not in tags and name not in allow
    ]
    for name, entry in sorted(allow.items()):
        if name not in found:
            out.append(f"{ALLOW_FILE.name}: {name} is not a package on the checked branch; delete its entry")
        elif f"{name}-v{found[name]}" in tags:
            out.append(f"{ALLOW_FILE.name}: {name} {found[name]} is tagged; delete its entry ({reason_of(entry)})")
        elif (late := lapsed(entry, today)) is not None:
            out.append(f"{ALLOW_FILE.name}: {name} {found[name]} {late}; tag it, or extend `until` with the reason it still waits")
    return out


_TAG = re.compile(r"(?P<name>.+)-v(?P<version>\d+\.\d+\.\d+)")


def versions_at(repo: Path, specs: list[tuple[str, str]]) -> dict[tuple[str, str], str | None]:
    """The version `packages/<name>/pyproject.toml` declares at each `(rev, name)`, read through one `git cat-file --batch`.

    One process for all of them: a call per tag was 343 `git show` runs, ten seconds of the gate (measured 2026-11-27).
    """
    if not specs:
        return {}
    wanted = "".join(f"{rev}:packages/{name}/pyproject.toml\n" for rev, name in specs).encode()
    try:
        done = subprocess.run(["git", "cat-file", "--batch"], cwd=repo, input=wanted, capture_output=True, check=False, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return dict.fromkeys(specs)
    out: dict[tuple[str, str], str | None] = {}
    at = 0
    for spec in specs:
        end = done.stdout.index(b"\n", at)
        header = done.stdout[at:end].split()
        at = end + 1
        text = None
        if len(header) == 3 and header[1] == b"blob":
            size = int(header[2])
            text = done.stdout[at : at + size].decode("utf-8", errors="replace")  # lossy-ok: display: a pyproject read for its version
            at += size + 1
        version = tomllib.loads(text)["project"].get("version") if text else None
        out[spec] = version if isinstance(version, str) else None
    return out


def mismatched_tags(repo: Path, tags: set[str], found: dict[str, str], allow: dict[str, object], today: date) -> list[str]:
    """Tags of current packages whose commit declares another version, minus the ones allowed; stale allowances fail too."""
    wrong: dict[str, str] = {}
    named = [(tag, m) for tag in sorted(tags) if (m := _TAG.fullmatch(tag)) is not None and m["name"] in found]
    declared_at = versions_at(repo, [(f"refs/tags/{tag}", m["name"]) for tag, m in named])
    for tag, m in named:
        declared = declared_at[(f"refs/tags/{tag}", m["name"])]
        if declared is not None and declared != m["version"]:
            wrong[tag] = declared
    out = [
        f"tag {tag} points at a commit that declares {declared} (a tag holds the version it names; cut a new tag, never move this one, "
        f"or list it under [mismatched-tag] in {ALLOW_FILE.name} with a reason)"
        for tag, declared in wrong.items()
        if tag not in allow
    ]
    out += [
        f"{ALLOW_FILE.name}: [mismatched-tag] {tag} is not mismatched or not a tag; delete its entry"
        for tag in sorted(allow)
        if tag not in wrong
    ]
    out += [
        f"{ALLOW_FILE.name}: [mismatched-tag] {tag} {late}; extend `until` with the reason it still stands"
        for tag in sorted(allow)
        if tag in wrong and (late := lapsed(allow[tag], today)) is not None
    ]
    return out


def pushed_problems(repo: Path, tags: Sequence[str], table: dict[str, dict[str, object]], today: date) -> list[str]:
    """The tag-consistency check for the tags a push carries, and only that: each tag's commit declares the version its name says.

    No `origin/main`, no network: the untagged-version check is the gate's, and it deadlocks a release tag (main declares a version whose
    tag is the very one being pushed). Allowances count only for the tags named here.
    """
    wanted = set(tags)
    found: dict[str, str] = {}
    for tag in sorted(wanted):
        found.update(versions(repo, f"refs/tags/{tag}"))
    allowed = table.get("mismatched-tag", {})
    mismatched = {tag: entry for tag, entry in allowed.items() if tag in wanted}
    return mismatched_tags(repo, wanted, found, mismatched, today)


def _mark_unjudged(repo: Path, reason: str) -> None:
    """Tell the gate this pass depends on the network, not on the tree: `gate_runner passed` then records nothing
    (gate_runner.state.UNJUDGED)."""
    found = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "gate-unjudged"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if found.returncode == 0 and found.stdout.strip():
        Path(found.stdout.strip()).write_text(reason + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--rev", default="origin/main", help="the branch whose versions must be tagged")
    parser.add_argument("--allow", type=Path, default=ALLOW_FILE)
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="the date the entries are judged on")  # noqa: DTZ011
    parser.add_argument("--tags", nargs="+", metavar="TAG", help="check only these pushed tags (a tag-only push)")
    args = parser.parse_args(argv)
    repo = args.repo
    if args.tags:
        table = tomllib.loads(args.allow.read_text(encoding="utf-8")) if args.allow.is_file() else {}
        bad = pushed_problems(repo, args.tags, table, args.today)
        for line in bad:
            sys.stderr.write(f"tag-check: {line}\n")
        return 1 if bad else 0
    git(repo, "fetch", "--quiet", args.remote, args.rev.removeprefix(f"{args.remote}/"))  # best effort: a stale ref only checks older state
    if git(repo, "rev-parse", "--verify", "--quiet", args.rev) is None:
        sys.stderr.write(f"tag-check: {args.rev} not found; nothing to check\n")
        return 0
    tags, from_remote = remote_tags(repo, args.remote)
    if not from_remote:
        sys.stderr.write(f"tag-check: {args.remote} unreachable; checked the local tags\n")
        _mark_unjudged(repo, "tag-check could not reach the remote")
    table = tomllib.loads(args.allow.read_text(encoding="utf-8")) if args.allow.is_file() else {}
    found = versions(repo, args.rev)
    allow: dict[str, object] = table.get("allow", {})
    mismatched: dict[str, object] = table.get("mismatched-tag", {})
    bad = problems(found, tags, allow, args.today) + mismatched_tags(repo, tags, found, mismatched, args.today)
    for line in bad:
        sys.stderr.write(f"tag-check: {line}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
