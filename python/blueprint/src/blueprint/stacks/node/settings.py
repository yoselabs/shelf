from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

from blueprint.stacks.node.design_rules import vitest_config

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.engine.ownership import Part

VITE_CONFIGS = tuple(f"vite.config.{ext}" for ext in ("ts", "js", "mts", "mjs", "cts", "cjs"))
_VITEST_CONFIGS = tuple(name.replace("vite.", "vitest.", 1) for name in VITE_CONFIGS)
_SETTINGS_FILES = {
    "lint": ("biome.json", "biome.jsonc"),
    "types": ("tsconfig.json",),
    "tests": (*_VITEST_CONFIGS, *VITE_CONFIGS),
    "architecture": (".dependency-cruiser.cjs", ".dependency-cruiser.js", ".dependency-cruiser.mjs"),
    "unused code": ("knip.json", "knip.jsonc", "knip.ts", "knip.js"),
}
_COVERAGE_MAXIMUM = 100
_COVERAGE_METRICS = ("lines", "branches", "functions", "statements")


@dataclass(frozen=True)
class ConfigOrigin:
    path: str
    origin: Literal["local", "workspace"]
    base: str


@dataclass(frozen=True)
class NodeSettings(Mapping[str, str]):
    configs: Mapping[str, ConfigOrigin]
    thresholds: Mapping[str, float]
    tests_available: bool
    coverage_evidence: str

    def __getitem__(self, job: str) -> str:
        return self.configs[job].path

    def __iter__(self) -> Iterator[str]:
        return iter(self.configs)

    def __len__(self) -> int:
        return len(self.configs)


def _node_settings_package(root: Path) -> dict[str, object]:
    path = root / "package.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return data if isinstance(data, dict) else {}


def _node_settings_config(repo: Path, folder: str, job: str) -> str:
    root = repo / folder
    if path := next((name for name in _SETTINGS_FILES[job] if (root / name).is_file()), ""):
        return (PurePosixPath(folder) / path).as_posix()
    key = {"tests": "vitest", "unused code": "knip"}.get(job)
    if key and isinstance(_node_settings_package(root).get(key), dict):
        return (PurePosixPath(folder) / "package.json").as_posix()
    return ""


def _node_settings_thresholds(repo: Path, config: ConfigOrigin | None) -> tuple[dict[str, float], str]:
    if config is None:
        return {}, "no coverage configuration"
    path = repo / config.path
    try:
        data = _node_settings_package(path.parent).get("vitest") if path.name == "package.json" else vitest_config.read(path)
    except vitest_config.StaticConfigError:
        return {}, f"{config.path}: coverage thresholds are not statically provable"
    if not isinstance(data, dict):
        return {}, f"{config.path}: no coverage settings object"
    test = data.get("test")
    coverage = test.get("coverage") if isinstance(test, dict) else None
    thresholds = coverage.get("thresholds") if isinstance(coverage, dict) and coverage.get("enabled") is not False else None
    if not isinstance(thresholds, dict):
        return {}, f"{config.path}: no enabled coverage thresholds object"
    values = {
        metric: float(value)
        for metric in _COVERAGE_METRICS
        if isinstance(value := thresholds.get(metric), (int, float)) and not isinstance(value, bool) and 0 < value <= _COVERAGE_MAXIMUM
    }
    evidence = ", ".join(f"{metric}={value:g}" for metric, value in values.items()) or "no positive numeric coverage thresholds"
    return values, f"{config.path}: {evidence}"


def resolve_settings(repo: Path, part: Part) -> NodeSettings:
    configs: dict[str, ConfigOrigin] = {}
    for job in _SETTINGS_FILES:
        if path := _node_settings_config(repo, part.folder, job):
            configs[job] = ConfigOrigin(path, "local", part.folder)
        elif part.workspace and (path := _node_settings_config(repo, part.workspace, job)):
            configs[job] = ConfigOrigin(path, "workspace", part.workspace)
    packages = [_node_settings_package(repo / folder) for folder in (part.folder, part.workspace) if folder]
    available = "tests" in configs or any(
        "vitest" in dependencies
        for data in packages
        for key in ("dependencies", "devDependencies")
        if isinstance(dependencies := data.get(key), dict)
    )
    thresholds, evidence = _node_settings_thresholds(repo, configs.get("tests"))
    return NodeSettings(configs, thresholds, available, evidence)
