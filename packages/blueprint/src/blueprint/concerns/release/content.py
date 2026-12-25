"""`release.content`: what an artifact the repo ships holds (shelf-nbmm.67).

A consumer's zip shipped `build_zip.py` and the whole `tests/` folder to a client with every gate green: blueprint had no concept of a
released artifact. A repo declares one in `.config/blueprint.toml`:

    [[release]]
    artifact = "dist/ba-pack.zip"      # a .zip or a folder, relative to the repo root
    build = "just build"               # what produces it (named in the remediation; the row never runs it)
    deny = ["config.toml", "*.docx"]   # patterns that must not ship, on top of the dev tooling below
    allow = ["tests/fixtures/*"]       # an exception to the defaults, named

The row lists the artifact's members and fails on any that matches the default dev tooling or a declared `deny`, unless an `allow` names it.
An artifact not built yet is not checked (never a pass): the gate does not build it.
"""

from __future__ import annotations

import zipfile
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint import config
from blueprint.model import Finding, FixedBy, check, failing, not_checked, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Profile

# Dev tooling that has no business in a client's hands. Patterns match the member path or any folder or file name within it.
DEV_TOOLING = (
    "tests/*",
    "*/tests/*",
    "test_*.py",
    "conftest.py",
    "build*.py",
    "*/__pycache__/*",
    "__pycache__/*",
    "*.pyc",
    ".git*",
    "*/.git*",
    ".beads/*",
    ".env",
    ".env.*",
    "*.egg-info/*",
)
_SHOWN = 6


def _member_matches(member: str, patterns: tuple[str, ...]) -> bool:
    name = PurePosixPath(member).name
    return any(fnmatch(member, p) or fnmatch(name, p) for p in patterns)


def members(path: Path) -> list[str] | None:
    """The artifact's files, relative and posix, or None when it is neither a zip nor a folder."""
    if path.is_dir():
        return sorted(p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file())
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            return sorted(n for n in zf.namelist() if not n.endswith("/"))
    return None


def offending(found: list[str], entry: config.ReleaseEntry) -> list[str]:
    """Members that match the default dev tooling or a declared `deny`, minus the declared `allow`."""
    bad = (*DEV_TOOLING, *entry.deny)
    return [m for m in found if _member_matches(m, bad) and not _member_matches(m, entry.allow)]


def _judge_release(ctx: Context, entry: config.ReleaseEntry) -> Finding:
    path = ctx.repo / entry.artifact
    how = f"build it with `{entry.build}`" if entry.build else "build it"
    if not path.exists():
        return not_checked(f"{entry.artifact} is not built, so what it ships is not judged", f"{how}, then rerun the audit")
    found = members(path)
    if found is None:
        return failing(f"{entry.artifact} is neither a zip nor a folder", "declare a .zip or a folder as the artifact", FixedBy.OWNER)
    bad = offending(found, entry)
    if not bad:
        return passing(f"{entry.artifact}: {len(found)} file(s), none of them dev tooling or denied")
    shown = ", ".join(bad[:_SHOWN]) + (f" and {len(bad) - _SHOWN} more" if len(bad) > _SHOWN else "")
    return failing(
        f"{entry.artifact} ships {len(bad)} file(s) that are not for the reader: {shown}",
        f"leave them out of the build ({how} after); a file that must ship is named in `allow` of this [[release]]",
        FixedBy.OWNER,
    )


def _declared(profile: Profile) -> bool:
    """the repo declares a [[release]]"""
    return bool(profile.releases)


_declared.__doc__ = "the repo declares a [[release]]"


@check("release.content", "an artifact the repo ships holds no dev tooling and nothing it denies", applies=_declared)
def content(ctx: Context) -> Finding:
    """One `[[release]]` is judged per run; the first bad one speaks, since each names its own artifact."""
    findings = [_judge_release(ctx, config.ReleaseEntry(*entry)) for entry in ctx.profile.releases]
    return next((f for f in findings if f.verdict.is_bad), findings[0])
