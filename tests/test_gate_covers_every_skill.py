from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SKILLS = _ROOT / "skills"


def _skill_dirs() -> list[Path]:
    if not _SKILLS.is_dir():
        return []
    return sorted(p.parent for p in _SKILLS.glob("*/SKILL.md"))


_MIN_SKILLS = 1


def test_the_walk_found_the_skills() -> None:
    assert len(_skill_dirs()) >= _MIN_SKILLS


def test_every_skill_has_eval_coverage() -> None:
    uncovered = [p.name for p in _skill_dirs() if not any((_ROOT / "evals" / p.name).glob("*/prompt.md"))]
    assert not uncovered, (
        f"skill(s) with a SKILL.md but no evals/<name>/<case>/prompt.md, so `claude plugin eval` never "
        f"checks them: {uncovered}. Add a case before marking the catalog entry active."
    )
