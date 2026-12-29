from __future__ import annotations

import json
import tomllib
from pathlib import Path

from gate_runner_python.graph import member_paths, package_path, repository

_ROOT = Path(__file__).resolve().parents[1]
_CATALOG = repository(_ROOT) / "catalog"
_SKILLS = repository(_ROOT) / "skills"

_SKILL_KIND = "skill"
_UI_KIND = "ui-lib"
_UI = repository(_ROOT) / "typescript"

_MIN_ENTRIES = 20


def _entries() -> list[tuple[str, dict[str, object], Path]]:
    out = []
    for path in sorted(_CATALOG.glob("*.toml")):
        cfg = tomllib.loads(path.read_text(encoding="utf-8"))
        out.append((str(cfg["name"]), cfg, path))
    return out


def test_the_walk_found_the_catalog() -> None:
    entries = _entries()
    assert len(entries) >= _MIN_ENTRIES, f"only {len(entries)} catalog entries found under {_CATALOG} — expected at least {_MIN_ENTRIES}"


def _ui_manifest(name: str) -> Path:
    return _UI / name.removeprefix("ui-") / "package.json"


def _present(name: str, cfg: dict[str, object]) -> bool:
    if cfg.get("kind") == _SKILL_KIND:
        return (_SKILLS / str(cfg.get("unit", name)) / "SKILL.md").is_file()
    if cfg.get("kind") == _UI_KIND:
        return _ui_manifest(name).is_file()
    return name in member_paths(_ROOT)


def test_every_catalog_entry_names_a_real_package_or_skill() -> None:
    missing = [name for name, cfg, _ in _entries() if not _present(name, cfg)]
    assert not missing, f"catalog entries with no package/skill on disk: {missing}"


def test_every_package_has_a_catalog_entry() -> None:
    catalogued = {name for name, _, _ in _entries()}
    on_disk = set(member_paths(_ROOT)) | {f"ui-{p.parent.name}" for p in _UI.glob("*/package.json") if p.parent.name != "factory"}
    assert on_disk, "no packages found — the walk is vacuous"
    uncatalogued = sorted(on_disk - catalogued)
    assert not uncatalogued, f"package(s) with no catalog entry, so no consumer can find them: {uncatalogued}"


def test_catalog_release_matches_the_package_version() -> None:
    drifted: list[str] = []
    for name, cfg, path in _entries():
        if cfg.get("kind") == _SKILL_KIND:
            continue
        if cfg.get("kind") == _UI_KIND:
            version = json.loads(_ui_manifest(name).read_text(encoding="utf-8"))["version"]
        else:
            version = tomllib.loads((package_path(_ROOT, name) / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        expected = f"{name}-v{version}"
        actual = cfg.get("release")
        if actual != expected:
            shown = "<absent>" if actual is None else str(actual)
            drifted.append(f"{path.name}: release={shown}, package version is {version} (expected {expected!r})")

    assert not drifted, (
        "catalog `release` disagrees with the package's own version:\n  "
        + "\n  ".join(drifted)
        + "\n\nBump `release` in the same change as the version. A stale `release` never breaks "
        "a build — it just makes a consumer pin an older tag or conclude a capability is missing."
    )
