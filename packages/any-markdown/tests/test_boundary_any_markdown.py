from __future__ import annotations

from pathlib import Path

import any_markdown


def test_knows_nothing_about_a_consumers_identity_rules() -> None:
    assert not hasattr(any_markdown, "canonical_id")
    assert not any("kay://" in py.read_text(encoding="utf-8") for py in Path(any_markdown.__file__).parent.rglob("*.py"))
