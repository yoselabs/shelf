"""An oversize python folder's `layout.service-structure` finding proposes how to group its modules: advice, never judged."""

from __future__ import annotations

import dataclasses
from datetime import date
from typing import TYPE_CHECKING

from blueprint import stack_seam, status
from blueprint.concerns.layout.grouping import proposal
from blueprint.model import Verdict
from blueprint.runner import run
from hypothesis import given
from hypothesis import strategies as st

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    import pytest
    from blueprint.testing import Repo

_ROW = "layout.service-structure"
_HEADER = "proposed grouping of src/app/"


def _folder(*, back: bool = False) -> dict[str, str]:
    """26 modules and `__init__`: two chains of 6 (`a*`, `b*`), a `base` every one of them imports, 13 modules importing nothing."""
    files = {"__init__": "", "base": "", **{f"lone{i:02}": "" for i in range(13)}}
    for side in "ab":
        for i in range(6):
            lines = ["from app import base"]
            lines += [f"from .{side}{j} import x" for j in range(i)][-2:]
            files[f"{side}{i}"] = "\n".join(lines) + "\n"
    files["a3"] += "from app.b3 import x\n"
    if back:
        files["b4"] += "import app.a4\n"
    return files


def _write(repo: Repo, files: dict[str, str], *, reverse: bool = False) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("tests/test_app.py", "")
    for name in sorted(files, reverse=reverse):
        repo.write(f"src/app/{name}.py", files[name])


def _row(repo: Repo):
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 23)).rows}[_ROW]


def _proposal(repo: Repo) -> str:
    text = _row(repo).remediation
    assert _HEADER in text
    return text[text.index(_HEADER) :]


def test_the_finding_proposes_groups_and_names_the_shared_modules(repo: Repo) -> None:
    _write(repo, _folder())
    out = _proposal(repo)
    assert "shared (imported by 4+ modules): base\n" in out
    assert "group 1 (6): a0, a1, a2, a3, a4, a5\n" in out
    assert "group 2 (6): b0, b1, b2, b3, b4, b5\n" in out
    assert "ungrouped: lone00, lone01," in out
    assert "cross both ways" not in out  # a -> b only: acyclic as it stands


def test_imports_crossing_in_both_directions_are_listed(repo: Repo) -> None:
    _write(repo, _folder(back=True))
    out = _proposal(repo)
    assert "cross both ways" in out
    assert "group 1 -> group 2: a3 -> b3" in out
    assert "group 2 -> group 1: b4 -> a4" in out


def test_the_same_tree_written_in_another_order_gives_the_same_text(repo: Repo) -> None:
    _write(repo, _folder(back=True))
    first = _proposal(repo)
    for name in _folder():
        (repo.root / f"src/app/{name}.py").unlink()
    _write(repo, _folder(back=True), reverse=True)
    assert _proposal(repo) == first


def test_a_module_that_does_not_parse_still_gets_a_proposal_for_the_rest(repo: Repo) -> None:
    _write(repo, _folder() | {"lone00": "def (:\n"})
    assert "group 1 (6): a0" in _proposal(repo)


def test_a_folder_with_nothing_to_group_gets_no_proposal(repo: Repo) -> None:
    _write(repo, {"__init__": "", **{f"m{i:02}": "" for i in range(26)}})
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "proposed grouping" not in row.remediation


def test_the_proposal_changes_no_verdict_no_digest_and_no_frozen_number(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    _write(repo, _folder())
    repo.commit()

    def judged() -> tuple[Verdict, str, str]:
        planned = status.judged(repo.root, repo.env, audit=True, concern=None)
        built = status.build(repo.root, repo.env, planned.run, planned.fixable)
        row = _row(repo)
        return row.verdict, row.evidence, built.digest

    with_it = judged()
    assert _HEADER in status.text(status.build(repo.root, repo.env, run(repo.root, env=repo.env)))
    python = stack_seam.LAYOUTS["python"]
    monkeypatch.setitem(stack_seam.LAYOUTS, "python", dataclasses.replace(python, imports=stack_seam.no_imports))
    assert judged() == with_it
    assert _HEADER not in _row(repo).remediation
    repo.write(".config/ratchets.json", '{"layout.service-structure": {"src/app/": 27}}\n')
    frozen = _row(repo)
    monkeypatch.setitem(stack_seam.LAYOUTS, "python", python)
    assert _row(repo) == frozen
    assert frozen.verdict is Verdict.PASSING


_NAMES = [f"m{i}" for i in range(12)]
_GRAPHS = st.dictionaries(st.sampled_from(_NAMES), st.sets(st.sampled_from(_NAMES))).map(
    lambda g: {m: sorted(t for t in g[m] if t != m and t in g) for m in g}
)


@given(_GRAPHS)
def test_any_import_graph_ends_in_the_same_text_whatever_its_order_and_names_no_module_twice(graph: dict[str, list[str]]) -> None:
    out = proposal("pkg/", graph)
    assert proposal("pkg/", {m: list(reversed(graph[m])) for m in reversed(list(graph))}) == out
    members = [line.split(": ", 1)[1] for line in out.splitlines() if line.startswith(("  shared", "  group ", "  ungrouped"))]
    listed = [name for line in members for name in line.split(", ")]
    assert not out or sorted(listed) == sorted(graph)
