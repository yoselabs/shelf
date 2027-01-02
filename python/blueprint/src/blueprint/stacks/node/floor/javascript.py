from __future__ import annotations

import json
import posixpath
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files, parts_folder
from blueprint.config_at import read_jsonc
from blueprint.floor.judge import Judge, fixtures, one_file, paths, toml_file, under
from blueprint.model_walk import toml_table
from blueprint.stacks.node.tools import biome, floor_biome, floor_tsc

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date

_HERE = Path(__file__).resolve().parent
BIOME_BASE = f"{parts_folder.FOLDER}/{floor_biome.BASE}"
TSC_BASE = f"{parts_folder.FOLDER}/{floor_tsc.BASE}"


def bases() -> dict[str, str]:
    sources = {floor_biome.BASE: floor_biome.BASE, floor_tsc.BASE: floor_tsc.SOURCE}
    return {name: (_HERE / source).read_text(encoding="utf-8") for name, source in sources.items()}


def biome_base() -> dict[str, object]:
    return toml_table(json.loads(bases()[floor_biome.BASE]))


def _beside(path: str, target: str) -> str:
    return posixpath.normpath(posixpath.join(posixpath.dirname(path), target))


def _repo_files(listed: list[str]) -> list[str]:
    return [p for p in listed if floor_biome.INSTALLED not in p.split("/") and not p.startswith(f"{parts_folder.FOLDER}/")]


class _Chains:
    def __init__(self, judge: Judge, listed: list[str]) -> None:
        self.judge = judge
        self.listed = listed
        self.base = biome_base()

    def read(self, path: str) -> dict[str, object] | None:
        return read_jsonc(self.judge.repo / path) if (self.judge.repo / path).is_file() else None

    def biome(self, path: str, seen: set[str]) -> bool:
        config = self.read(path)
        if config is None or path in seen:
            return False
        seen.add(path)
        if path not in self.judge.seen:
            self.judge.seen.add(path)
            self.settings(path, config)
        reached = [self.follow(path, item, seen) for item in floor_biome.extends(config)]
        return any(reached)

    def follow(self, path: str, item: str, seen: set[str]) -> bool:
        if item == floor_biome.ROOT_REFERENCE:
            roots = [name for name in floor_biome.CONFIGS if name in self.listed and name != path]
            reached = [self.biome(name, seen) for name in roots]
            return any(reached)
        target = _beside(path, item)
        if target == BIOME_BASE:
            return True
        if not item.startswith(".") and not (self.judge.repo / target).is_file():
            self.judge.refuse(path, f"{floor_biome.NAME}.extends", f"takes `{item}`, a config the floor cannot read")
            return False
        return self.biome(target, seen)

    def settings(self, path: str, config: dict[str, object]) -> None:
        vcs = toml_table(config, "vcs")
        if vcs.get("enabled") is True and vcs.get("useIgnoreFile") is True and biome.ignored_tracked(self.judge.repo, path):
            self.judge.refuse(path, f"{floor_biome.NAME}.vcs", "lets Git ignores hide tracked Biome-readable files")
        for key, why in floor_biome.weaknesses(config, self.base):
            self.judge.refuse(path, f"{floor_biome.NAME}.{key}", why)
        folder = posixpath.dirname(path)
        for includes, off, found in floor_biome.overrides(config, self.base):
            for key, why in found:
                self.judge.refuse(path, f"{floor_biome.NAME}.{key}", why)
            for code in off:
                for pattern in includes or ["**"]:
                    self.judge.ignored(path, "overrides", code, pattern, one_file(self.judge.repo, folder, pattern))

    def tsc(self, path: str, seen: set[str]) -> bool:
        config = self.read(path)
        if config is None or path in seen:
            return False
        seen.add(path)
        if path not in self.judge.seen:
            self.judge.seen.add(path)
            for key, why in floor_tsc.weaknesses(config):
                self.judge.refuse(path, f"{floor_tsc.NAME}.{key}", why)
        reached = [self.tsc_follow(path, item, seen) for item in floor_tsc.extends(config)]
        return any(reached)

    def tsc_follow(self, path: str, item: str, seen: set[str]) -> bool:
        if not item.startswith("."):
            self.judge.refuse(path, f"{floor_tsc.NAME}.extends", f"takes `{item}`, a config the floor cannot read")
            return False
        target = _beside(path, item)
        if target != TSC_BASE and not (self.judge.repo / target).is_file():
            target += floor_tsc.SUFFIX
        return target == TSC_BASE or self.tsc(target, seen)


def problems(repo: Path, today: date, known: Sequence[str] | None = None) -> list[str]:
    judge = Judge(repo, today)
    judge_into(judge, known)
    return judge.found


def reaches(repo: Path, path: str, today: date) -> bool:
    chains = _Chains(Judge(repo, today), [name for name in floor_biome.CONFIGS if (repo / name).is_file()])
    return chains.tsc(path, set()) if floor_tsc.judged(posixpath.basename(path)) else chains.biome(path, set())


def _configs(chains: _Chains) -> None:
    for path in chains.listed:
        if posixpath.basename(path) in floor_biome.CONFIGS and not chains.biome(path, set()):
            chains.judge.unreached.append((floor_biome.NAME, path))
            chains.judge.found.append(f'{path}: {floor_biome.NAME} does not reach the floor: "extends": ["{base_from(path, BIOME_BASE)}"]')
    for path in chains.listed:
        if not floor_tsc.judged(posixpath.basename(path)) or floor_tsc.holds_no_code(chains.read(path) or {}):
            continue
        if not chains.tsc(path, set()):
            chains.judge.unreached.append((floor_tsc.NAME, path))
            chains.judge.found.append(f'{path}: {floor_tsc.NAME} does not reach the floor: "extends": "{base_from(path, TSC_BASE)}"')


def base_from(path: str, base: str) -> str:
    found = posixpath.relpath(base, posixpath.dirname(path) or ".")
    return found if found.startswith("../") else f"./{found}"


def _pinned_versions(judge: Judge, listed: list[str]) -> None:
    pinned: list[tuple[str, str]] = []
    for path in listed:
        if posixpath.basename(path) == floor_biome.PACKAGES:
            pinned += [(path, found) for found in floor_biome.dependencies(read_jsonc(judge.repo / path))]
        if path in floor_biome.PINS:
            pinned += [(path, found) for found in floor_biome.pins(toml_table(toml_file(judge.repo, path) or {}, "tools"))]
    for path, found in pinned:
        accepts = floor_biome.pinned if path in floor_biome.PINS else floor_biome.accepts
        if not accepts(found):
            judge.refuse(
                path,
                f"{floor_biome.NAME}.version",
                f"is {found}, needs {floor_biome.VERSION} or a newer supported stable minimum",
            )


def judge_into(judge: Judge, known: Sequence[str] | None = None) -> None:
    repo = judge.repo
    files = known if known is not None else code_files.listed(repo, code_files.NODE)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    if not files:
        return
    skipped = fixtures(repo)
    listed = [p for p in _repo_files(paths(repo)) if not under(p, skipped)]
    _configs(_Chains(judge, listed))
    _pinned_versions(judge, listed)
