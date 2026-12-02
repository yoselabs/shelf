"""Static fitness of every `skills/<name>/` (ADR 0014, docs/skill-authoring.md §3, §10).

`claude plugin validate` accepts a skill whose `name` differs from its directory and a
1,620-char description (measured 2026-10-10), so the shelf enforces both. A skill is also
catalogued (`Kind: skill`) and the catalog must not name a skill that has no unit directory.
Live evals stay out of the gate; this is the static half.
"""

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
    """The top-level `key: value` lines of the leading `---` block (single-line values)."""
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
    assert len(_SKILL_MDS) >= 2  # blueprint, shelf-scan


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_name_equals_directory(skill_md: Path) -> None:
    assert _frontmatter(skill_md).get("name") == skill_md.parent.name


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_description_fits_the_standard(skill_md: Path) -> None:
    description = _frontmatter(skill_md).get("description", "")
    assert description, "a skill without a description is never listed"
    assert len(description) <= _MAX_DESCRIPTION, f"{len(description)} chars > {_MAX_DESCRIPTION}"


def _skill_entries() -> list[dict[str, str]]:
    """Catalog entries of `kind = "skill"`; `unit` names the skills/ dir when it differs from the entry name."""
    entries = (tomllib.loads(p.read_text(encoding="utf-8")) for p in (_ROOT / "catalog").glob("*.toml"))
    return [{**e, "unit": e.get("unit", e["name"])} for e in entries if e.get("kind") == "skill"]


def test_every_skill_entry_in_the_catalog_has_a_unit_dir() -> None:
    missing = [e["name"] for e in _skill_entries() if not (_ROOT / "skills" / e["unit"] / "SKILL.md").is_file()]
    assert not missing, f"catalog says Kind: skill but skills/<name>/SKILL.md is absent: {missing}"


def test_every_skill_unit_dir_is_catalogued_as_a_skill() -> None:
    """A skill with no `Kind: skill` entry has no status, release or measured cost: invisible to RECONCILE."""
    catalogued = {e["unit"] for e in _skill_entries()}
    uncatalogued = [p.parent.name for p in _SKILL_MDS if p.parent.name not in catalogued]
    assert not uncatalogued, f'skills/<name>/ with no kind = "skill" catalog entry: {uncatalogued}'


def test_skill_release_names_the_entry() -> None:
    """`release` is `<entry name>-vX.Y.Z`; whether that tag exists is the lead's call at tag time."""
    bad = [e["name"] for e in _skill_entries() if not re.fullmatch(rf"{re.escape(e['name'])}-v\d+\.\d+\.\d+", e["release"])]
    assert not bad, f"skill catalog `release` not <name>-vX.Y.Z: {bad}"


def test_plugin_and_marketplace_versions_agree() -> None:
    """`claude plugin tag` refuses a disagreement; catch it before the tag does."""
    plugin = json.loads((_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    market = json.loads((_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in market["plugins"] if p["name"] == plugin["name"])
    assert entry["version"] == plugin["version"]


def test_eval_regex_graders_use_js_syntax() -> None:
    """`claude plugin eval` compiles patterns as JavaScript: inline `(?i)` throws and the grader fails every run.

    Found by the first live run of shelf-scan's case (2026-12-02); use the `flags:` key instead.
    """
    bad = [
        str(p.relative_to(_ROOT))
        for p in (_ROOT / "evals").glob("*/*/graders/*.md")
        if re.search(r"^pattern:.*\(\?[imsx]", p.read_text(encoding="utf-8"), re.MULTILINE)
    ]
    assert not bad, f"inline regex flags are invalid in plugin eval (use `flags: i`): {bad}"
