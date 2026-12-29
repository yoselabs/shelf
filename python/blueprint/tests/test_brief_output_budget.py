from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.runner import run

from blueprint import report

if TYPE_CHECKING:
    from blueprint.testing import Repo

PER_ROW = 500


def test_the_brief_form_takes_at_most_500_bytes_per_failing_row(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0.1.0"\n')
    out = report.gate(run(repo.root, env=repo.env))
    rows = [ln for ln in out.splitlines() if ln.startswith(("blueprint: ❌", "blueprint: ⚠"))]
    assert len(rows) >= 5, out
    assert len(out) <= 120 + PER_ROW * len(rows)
    assert max(len(ln.encode()) for ln in rows) <= PER_ROW + 100
