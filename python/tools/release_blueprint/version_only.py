from __future__ import annotations

import re
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from tools.release_blueprint import inventory_check, release_lock, release_records
from tools.workspace import revision_members, revision_package, revision_workspace

if TYPE_CHECKING:
    from pathlib import Path

SEMVER = re.compile(r"\d+\.\d+\.\d+")
FLOOR = re.compile(r"([\w.-]+)(\[[^\]]+\])?>=(\d+(?:\.\d+)*)(.*)")


@dataclass(frozen=True)
class Bump:
    path: str
    old: str
    new: str


def _floor(old: str, new: str, bumps: dict[str, Bump]) -> bool:
    before, after = FLOOR.fullmatch(old), FLOOR.fullmatch(new)
    return bool(
        before
        and after
        and before[1] in bumps
        and before[1] == after[1]
        and before[2] == after[2]
        and before[4] == after[4]
        and after[3] == bumps[before[1]].new
    )


def _requirements(old: object, new: object, bumps: dict[str, Bump]) -> bool:
    if not isinstance(old, list) or not isinstance(new, list) or len(old) != len(new):
        return False
    before: list[object] = old
    after: list[object] = new
    return all(a == b or (isinstance(a, str) and isinstance(b, str) and _floor(a, b, bumps)) for a, b in zip(before, after, strict=True))


def _project(old: str, new: str, bumps: dict[str, Bump]) -> bool:
    before, after = tomllib.loads(old), tomllib.loads(new)
    a, b = before["project"], after["project"]
    name = a["name"]
    if name in bumps and a["version"] == bumps[name].old and b["version"] == bumps[name].new:
        b["version"] = a["version"]
    if "dependencies" in a and "dependencies" in b and _requirements(a["dependencies"], b["dependencies"], bumps):
        b["dependencies"] = a["dependencies"]
    optional_a, optional_b = a.get("optional-dependencies", {}), b.get("optional-dependencies", {})
    if (
        optional_a.keys() == optional_b.keys()
        and all(_requirements(optional_a[k], optional_b[k], bumps) for k in optional_a)
        and "optional-dependencies" in a
        and "optional-dependencies" in b
    ):
        b["optional-dependencies"] = a["optional-dependencies"]
    return before == after


def _lock(old: str, new: str, bumps: dict[str, Bump], root: PurePosixPath) -> bool:
    versions = {name: (str(PurePosixPath(bump.path).parent.relative_to(root)), bump.old, bump.new) for name, bump in bumps.items()}
    return release_lock.equivalent(old, new, versions, lambda a, b: _floor(a, b, bumps))


def _readme(old: str, new: str, bumps: dict[str, Bump]) -> bool:
    before, after = old.splitlines(keepends=True), new.splitlines(keepends=True)
    if len(before) != len(after):
        return False
    for previous, current in zip(before, after, strict=True):
        if previous == current:
            continue
        expected = previous
        for name, bump in bumps.items():
            if previous.startswith(f"| {name} |"):
                pattern = rf"{re.escape(name)}-v{re.escape(bump.old)}(?![\w.])"
                expected = re.sub(pattern, f"{name}-v{bump.new}", previous)
        if expected != current:
            return False
    return True


def _raw(repo: Path, before: str, after: str) -> list[str]:
    raw = release_records.git(repo, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", before, after, "--").split("\0")
    if raw[-1] != "" or len(raw) % 2 != 1:
        msg = "cannot parse raw diff"
        raise ValueError(msg)
    paths: list[str] = []
    for header, path in zip(raw[:-1:2], raw[1::2], strict=True):
        old_mode, new_mode, _, _, status = header.removeprefix(":").split()
        if status != "M" or old_mode != new_mode or old_mode not in {"100644", "100755"}:
            msg = f"{path}: {status}, modes {old_mode} -> {new_mode}; only in-place modifications qualify"
            raise ValueError(msg)
        paths.append(path)
    return paths


def _bumps(blobs: dict[str, tuple[str, str]], kinds: dict[str, str]) -> dict[str, Bump]:
    bumps: dict[str, Bump] = {}
    for path, texts in blobs.items():
        if kinds[path] != "project":
            continue
        a, b = (tomllib.loads(text)["project"] for text in texts)
        if a.get("version") == b.get("version"):
            continue
        old, new = a["version"], b["version"]
        if not isinstance(old, str) or not isinstance(new, str) or not SEMVER.fullmatch(old) or not SEMVER.fullmatch(new):
            msg = f"{path}: versions are not X.Y.Z"
            raise ValueError(msg)
        if tuple(map(int, new.split("."))) <= tuple(map(int, old.split("."))):
            msg = f"{path}: version did not increase"
            raise ValueError(msg)
        bumps[a["name"]] = Bump(path, old, new)
    return bumps


def _kinds(repo: Path, rev: str) -> dict[str, str]:
    directories = revision_members(repo, rev, release_records.git)
    return {
        **{f"{directory}/pyproject.toml": "project" for directory in directories.values()},
        **{f"{directory}/CHANGELOG.md": "notes" for directory in directories.values()},
        **{f"catalog/{name}.toml": "catalog" for name in directories},
        "catalog/README.md": "catalog/README.md",
        str(revision_workspace(repo, rev, release_records.git) / "uv.lock"): "uv.lock",
        f"{directories['blueprint']}/{inventory_check.INVENTORY}": inventory_check.INVENTORY,
    }


def _catalog(path: str, old: str, new: str, bumps: dict[str, Bump]) -> bool:
    name = PurePosixPath(path).stem
    a, b = tomllib.loads(old), tomllib.loads(new)
    if name in bumps and a.get("release") == f"{name}-v{bumps[name].old}" and b.get("release") == f"{name}-v{bumps[name].new}":
        b["release"] = a["release"]
    return a == b


def _inventory(repo: Path, after: str, text: str) -> bool:
    paths = [f"{directory}/pyproject.toml" for directory in revision_members(repo, after, release_records.git).values()]
    manifests = {p: release_records.git(repo, "show", f"{after}:{p}") for p in paths}
    directory = revision_package(repo, after, "blueprint", release_records.git)
    policy = release_records.git(repo, "show", f"{after}:{directory}/{inventory_check.POLICY}")
    recorded, current = inventory_check.inventories(manifests, policy, text)
    return recorded == current


def _equivalent(location: tuple[Path, str], path: str, texts: tuple[str, str], bumps: dict[str, Bump], *, kinds: dict[str, str]) -> bool:
    repo, after = location
    old, new = texts
    rules = {
        "project": lambda: _project(old, new, bumps),
        "notes": lambda: True,
        "catalog/README.md": lambda: _readme(old, new, bumps),
        "catalog": lambda: _catalog(path, old, new, bumps),
        "uv.lock": lambda: _lock(old, new, bumps, revision_workspace(repo, after, release_records.git)),
        inventory_check.INVENTORY: lambda: _inventory(repo, after, new),
    }
    return rules[kinds[path]]()


def reason(repo: Path, before: str, after: str) -> str | None:
    path = "diff"
    try:
        paths, kinds = _raw(repo, before, after), _kinds(repo, after)
        for path in paths:
            if path not in kinds:
                return f"{path}: change is not only release versions or notes"
        blobs = {p: (release_records.git(repo, "show", f"{before}:{p}"), release_records.git(repo, "show", f"{after}:{p}")) for p in paths}
        bumps = _bumps(blobs, kinds)
        for path, texts in blobs.items():
            if not _equivalent((repo, after), path, texts, bumps, kinds=kinds):
                return f"{path}: change is not only release versions or notes"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError) as error:
        return f"{path}: cannot prove release-only change: {error}"
    return None
