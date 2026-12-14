"""Release package facts derived solely from caller-supplied manifests and tracked bytes."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.names import canonical_name

if TYPE_CHECKING:
    from collections.abc import Mapping


def table(value: object) -> dict[str, object]:
    """Validate a TOML table at the input boundary."""
    if not isinstance(value, dict):
        msg = "expected TOML table"
        raise TypeError(msg)
    return {str(key): item for key, item in value.items()}


def strings(value: object) -> tuple[str, ...]:
    """Validate a requirement array without discarding malformed entries."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        msg = "expected requirement strings"
        raise TypeError(msg)
    return tuple(sorted(str(item) for item in value))


@dataclass(frozen=True)
class Package:
    """One release package, with runtime, extras and development groups kept distinct."""

    name: str
    version: str
    subdirectory: str
    dependencies: tuple[str, ...]
    optional: tuple[tuple[str, tuple[str, ...]], ...]
    groups: tuple[tuple[str, tuple[str, ...]], ...]
    content_digest: str | None


@dataclass(frozen=True)
class ReleasePolicy:
    """Validated target rename and removal records."""

    renamed: tuple[tuple[str, str], ...] = ()
    removed: tuple[tuple[str, str, str], ...] = ()

    def __post_init__(self) -> None:
        for label, names in (("rename", [old for old, _ in self.renamed]), ("removal", [name for name, _, _ in self.removed])):
            if len(set(names)) != len(names):
                msg = f"duplicate inventory {label} key"
                raise ValueError(msg)

    @classmethod
    def from_text(cls, text: str) -> ReleasePolicy:
        policy = tomllib.loads(text)
        renamed: list[tuple[str, str]] = []
        removed: list[tuple[str, str, str]] = []
        for old, new in sorted(table(policy.get("renamed", {})).items()):
            if not isinstance(new, str):
                msg = f"{old}: renamed target must be a string"
                raise TypeError(msg)
            if not new.strip():
                msg = f"{old}: renamed target must be non-empty"
                raise ValueError(msg)
            renamed.append((canonical_name(old), canonical_name(new)))
        for name, value in sorted(table(policy.get("removed", {})).items()):
            row = table(value)
            if set(row) != {"at", "use"}:
                msg = f"{name}: removed row requires exactly at and use"
                raise ValueError(msg)
            at, use = row["at"], row["use"]
            if not isinstance(at, str) or not isinstance(use, str):
                msg = f"{name}: removed at/use must be strings"
                raise TypeError(msg)
            if not at.strip() or not use.strip():
                msg = f"{name}: removed at/use must be non-empty"
                raise ValueError(msg)
            removed.append((canonical_name(name), at, use))
        return cls(tuple(sorted(renamed)), tuple(sorted(removed)))

    def problems(self, live: set[str]) -> tuple[str, ...]:
        problems = [f"{old}: renamed target {new} is absent from inventory" for old, new in self.renamed if new not in live]
        problems.extend(f"{old}: renamed old name still live" for old, _ in self.renamed if old in live)
        problems.extend(f"{name}: removed package is still live" for name, _, _ in self.removed if name in live)
        problems.extend(f"{old}: self-rename is invalid" for old, new in self.renamed if old == new)
        targets = dict(self.renamed)
        problems.extend(
            f"{old}: rename chain {old} -> {new} -> {targets[new]} is invalid" for old, new in self.renamed if new in targets and old != new
        )
        conflicts = {old for old, _ in self.renamed} & {name for name, _, _ in self.removed}
        problems.extend(f"{name}: package is both renamed and removed" for name in conflicts)
        return tuple(sorted(problems))


@dataclass(frozen=True)
class Inventory:
    """An ordered immutable inventory suitable for packaging as canonical JSON."""

    packages: tuple[Package, ...]
    policy: ReleasePolicy = field(default_factory=ReleasePolicy)

    @classmethod
    def from_json(cls, text: str) -> Inventory:
        """Read canonical inventory JSON; invalid types raise TypeError, invalid values ValueError."""
        if not isinstance(text, str):
            msg = "inventory JSON must be text"
            raise TypeError(msg)
        payload = _inventory_fields(json.loads(text, object_pairs_hook=_inventory_json_object), {"packages", "policy"})
        packages = table(payload["packages"])
        inventory = cls(
            tuple(_inventory_package(name, row) for name, row in sorted(packages.items())),
            _inventory_json_policy(payload["policy"]),
        )
        if problems := inventory.policy.problems(set(packages)):
            raise ValueError("; ".join(problems))
        return inventory

    def to_json(self) -> str:
        payload = {"packages": {package.name: asdict(package) for package in self.packages}, "policy": asdict(self.policy)}
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def removal_problems(self, previous: Inventory, removal_map: str | None = None) -> tuple[str, ...]:
        policy = self.policy if removal_map is None else ReleasePolicy.from_text(removal_map)
        recorded = {old for old, _ in policy.renamed} | {name for name, _, _ in policy.removed}
        live = {package.name for package in self.packages}
        missing = tuple(
            f"{package.name}: absent without removed/renamed record" for package in previous.packages if package.name not in live | recorded
        )
        return tuple(sorted((*policy.problems(live), *missing)))


def _inventory_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    repeated = sorted(key for key, count in Counter(key for key, _ in pairs).items() if count > 1)
    if repeated:
        msg = f"duplicate inventory JSON keys: {', '.join(repeated)}"
        raise ValueError(msg)
    return dict(pairs)


def _inventory_json_policy(value: object) -> ReleasePolicy:
    policy = _inventory_fields(value, {"renamed", "removed"})
    renamed = tuple(
        sorted(
            (canonical_name(_inventory_string(row[0])), canonical_name(_inventory_string(row[1])))
            for row in _inventory_rows(policy["renamed"], 2)
        )
    )
    removed = tuple(
        sorted(
            (canonical_name(_inventory_string(row[0])), _inventory_string(row[1]), _inventory_string(row[2]))
            for row in _inventory_rows(policy["removed"], 3)
        )
    )
    return ReleasePolicy(renamed, removed)


def _inventory_fields(value: object, fields: set[str]) -> dict[str, object]:
    row = table(value)
    if set(row) != fields:
        msg = f"inventory requires exactly {', '.join(sorted(fields))}"
        raise ValueError(msg)
    return row


def _inventory_string(value: object) -> str:
    if not isinstance(value, str):
        msg = "inventory field must be a string"
        raise TypeError(msg)
    if not value.strip():
        msg = "inventory field must be non-empty"
        raise ValueError(msg)
    return value


def _inventory_rows(value: object, width: int) -> tuple[tuple[object, ...], ...]:
    if not isinstance(value, list):
        msg = "inventory rows must be an array"
        raise TypeError(msg)
    rows: list[tuple[object, ...]] = []
    for row in value:
        if not isinstance(row, list):
            msg = "inventory row must be an array"
            raise TypeError(msg)
        if len(row) != width:
            msg = f"inventory row requires {width} fields"
            raise ValueError(msg)
        rows.append(tuple(row))
    return tuple(rows)


def _inventory_scopes(value: object) -> tuple[tuple[str, tuple[str, ...]], ...]:
    scopes = tuple(sorted((_inventory_string(row[0]), strings(row[1])) for row in _inventory_rows(value, 2)))
    if len({name for name, _ in scopes}) != len(scopes):
        msg = "duplicate inventory dependency scope"
        raise ValueError(msg)
    return scopes


def _inventory_package(name: str, value: object) -> Package:
    row = _inventory_fields(value, {"name", "version", "subdirectory", "dependencies", "optional", "groups", "content_digest"})
    identity = _inventory_string(row["name"])
    subdirectory = _inventory_string(row["subdirectory"])
    path = PurePosixPath(subdirectory)
    if (
        identity != name
        or canonical_name(identity) != identity
        or len(path.parts) != 2
        or path.parts[0] != "packages"
        or path.name == ".."
        or path.as_posix() != subdirectory
    ):
        msg = f"invalid inventory package identity: {name}"
        raise ValueError(msg)
    digest = row["content_digest"]
    if digest is not None:
        digest = _inventory_string(digest)
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            msg = f"invalid inventory content digest: {name}"
            raise ValueError(msg)
    return Package(
        identity,
        _inventory_string(row["version"]),
        subdirectory,
        strings(row["dependencies"]),
        _inventory_scopes(row["optional"]),
        _inventory_scopes(row["groups"]),
        digest,
    )


def _groups(groups: dict[str, object], name: str, visiting: tuple[str, ...] = ()) -> tuple[str, ...]:
    if name in visiting or name not in groups:
        msg = f"invalid dependency group inclusion: {' -> '.join((*visiting, name))}"
        raise ValueError(msg)
    items = groups[name]
    if not isinstance(items, list):
        msg = f"invalid dependency group: {name}"
        raise TypeError(msg)
    requirements: list[str] = []
    for item in items:
        if isinstance(item, str):
            requirements.append(item)
        else:
            inclusion = table(item)
            if set(inclusion) != {"include-group"} or not isinstance(inclusion["include-group"], str):
                msg = f"invalid dependency group inclusion: {name}"
                raise ValueError(msg)
            requirements.extend(_groups(groups, inclusion["include-group"], (*visiting, name)))
    return tuple(sorted(requirements))


def _project(manifest: dict[str, object], path: str) -> dict[str, object]:
    if "project" not in manifest:
        msg = f"{path}: missing [project]"
        raise ValueError(msg)
    if not isinstance(manifest["project"], dict):
        msg = f"{path}: [project] must be a table"
        raise TypeError(msg)
    project = table(manifest["project"])
    for key in ("name", "version"):
        if key not in project:
            msg = f"{path}: missing project.{key}"
            raise ValueError(msg)
        if not isinstance(project[key], str):
            msg = f"{path}: project.{key} must be a string"
            raise TypeError(msg)
    return project


def build_inventory(manifests: Mapping[str, str], tracked_files: Mapping[str, Mapping[str, bytes]], *, removal_map: str = "") -> Inventory:
    """Build from repo-relative manifest paths and complete tracked package file lists.

    Missing or empty file lists mean unknown content, never an empty-content assertion. Paths
    and lengths frame the hash so renames and byte-boundary changes affect identity.
    The caller owns enumeration; this function performs no filesystem or Git reads.
    """
    packages: dict[str, Package] = {}
    for path, text in sorted(manifests.items()):
        manifest_path = PurePosixPath(path)
        if len(manifest_path.parts) != 3 or manifest_path.parts[0] != "packages" or manifest_path.name != "pyproject.toml":
            msg = f"expected packages/*/pyproject.toml: {path}"
            raise ValueError(msg)
        manifest = tomllib.loads(text)
        project = _project(manifest, path)
        name = canonical_name(str(project["name"]))
        if name in packages:
            msg = f"duplicate package: {name}"
            raise ValueError(msg)
        digest = None
        if tracked_files.get(name):
            content = hashlib.sha256()
            for filename, data in sorted(tracked_files[name].items()):
                encoded = filename.encode("utf-8")
                content.update(len(encoded).to_bytes(8, "big") + encoded + len(data).to_bytes(8, "big") + data)
            digest = content.hexdigest()
        optional = table(project.get("optional-dependencies", {}))
        groups = table(manifest.get("dependency-groups", {}))
        packages[name] = Package(
            name,
            str(project["version"]),
            str(manifest_path.parent),
            strings(project.get("dependencies", [])),
            tuple((key, strings(value)) for key, value in sorted(optional.items())),
            tuple((key, _groups(groups, key)) for key in sorted(groups)),
            digest,
        )
    return Inventory(tuple(packages[name] for name in sorted(packages)), ReleasePolicy.from_text(removal_map))
