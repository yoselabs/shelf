from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SKILL_MDS = sorted((_ROOT / "skills").glob("*/SKILL.md"))
_MAX_DESCRIPTION = 1024


def _frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines
    assert lines[0] == "---", path.name
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            return out
        key, sep, value = line.partition(": ")
        if sep and not line.startswith(" "):
            out[key] = value.strip()
    msg = f"{path}: frontmatter never closes"
    raise AssertionError(msg)


def test_the_walk_found_the_skills() -> None:
    assert len(_SKILL_MDS) >= 2


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_name_equals_directory(skill_md: Path) -> None:
    assert _frontmatter(skill_md).get("name") == skill_md.parent.name


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_description_fits_the_standard(skill_md: Path) -> None:
    description = _frontmatter(skill_md).get("description", "")
    assert description, "a skill without a description is never listed"
    assert len(description) <= _MAX_DESCRIPTION, f"{len(description)} chars > {_MAX_DESCRIPTION}"


def _skill_entries() -> list[dict[str, str]]:
    entries = (tomllib.loads(p.read_text(encoding="utf-8")) for p in (_ROOT / "catalog").glob("*.toml"))
    return [{**e, "unit": e.get("unit", e["name"])} for e in entries if e.get("kind") == "skill"]


def test_every_skill_entry_in_the_catalog_has_a_unit_dir() -> None:
    missing = [e["name"] for e in _skill_entries() if not (_ROOT / "skills" / e["unit"] / "SKILL.md").is_file()]
    assert not missing, f"catalog says Kind: skill but skills/<name>/SKILL.md is absent: {missing}"


def test_every_skill_unit_dir_is_catalogued_as_a_skill() -> None:
    catalogued = {e["unit"] for e in _skill_entries()}
    uncatalogued = [p.parent.name for p in _SKILL_MDS if p.parent.name not in catalogued]
    assert not uncatalogued, f'skills/<name>/ with no kind = "skill" catalog entry: {uncatalogued}'


def test_skill_release_names_the_entry() -> None:
    bad = [e["name"] for e in _skill_entries() if not re.fullmatch(rf"{re.escape(e['name'])}-v\d+\.\d+\.\d+", e["release"])]
    assert not bad, f"skill catalog `release` not <name>-vX.Y.Z: {bad}"


def test_plugin_and_marketplace_versions_agree() -> None:
    plugin = json.loads((_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    market = json.loads((_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in market["plugins"] if p["name"] == plugin["name"])
    assert entry["version"] == plugin["version"]


def test_eval_regex_graders_use_js_syntax() -> None:
    bad = [
        str(p.relative_to(_ROOT))
        for p in (_ROOT / "evals").glob("*/*/graders/*.md")
        if re.search(r"^pattern:.*\(\?[imsx]", p.read_text(encoding="utf-8"), re.MULTILINE)
    ]
    assert not bad, f"inline regex flags are invalid in plugin eval (use `flags: i`): {bad}"
