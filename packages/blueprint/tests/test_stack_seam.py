"""The Stack seam (audit 2026-12-22, refactor R6): a new stack plugs into `layout.service-structure` with a diff inside its own module."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint import stack_seam
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    import pytest
    from blueprint.testing import Repo

_ROW = "layout.service-structure"


def _go_layout(service: stack_seam.Service) -> list[str]:
    loose = [f for f in service.files if f.endswith(".go") and not f.startswith(("cmd/", "internal/"))]
    return [f"{service.at(f)} sits outside cmd/ or internal/" for f in loose]


def _go() -> stack_seam.Stack:
    return stack_seam.Stack("go", profiles=("go",), suffixes=(".go",), layout=_go_layout, standard="cmd/ and internal/")


def _row(repo: Repo):
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 22)).rows}[_ROW]


def test_the_shipped_stacks_are_keyed_by_language() -> None:
    run  # noqa: B018 -- importing the runner loads every concern, which registers the stacks
    assert {"python", "node"} <= set(stack_seam.LAYOUTS)
    assert stack_seam.LAYOUTS["python"].suffixes == (".py",)


def test_a_go_stack_registered_in_the_test_is_judged_by_its_own_layout(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(stack_seam.LAYOUTS, "go", _go())
    repo.write("go.mod", "module x\n")
    repo.write("cmd/app/main.go", "package main\n")
    assert _row(repo).verdict is Verdict.PASSING
    repo.write("stray.go", "package main\n")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "stray.go sits outside cmd/ or internal/" in row.evidence
    assert "go: cmd/ and internal/" in row.remediation


def test_a_go_stack_brings_its_suffixes_into_the_folder_cap(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(stack_seam.LAYOUTS, "go", _go())
    repo.write("go.mod", "module x\n")
    for i in range(26):
        repo.write(f"cmd/app/f{i}.go", "package main\n")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "cmd/app/ holds 26 files" in row.evidence
    assert "proposed grouping" not in row.remediation  # no stack reader of imports, so no proposal


def test_a_stack_with_no_registered_layout_is_no_service_and_nothing_falls_back_to_python(repo: Repo) -> None:
    repo.write("go.mod", "module x\n")
    for i in range(30):
        repo.write(f"cmd/f{i}.py", "")
    row = _row(repo)
    assert row.verdict is Verdict.NOT_APPLICABLE, row.evidence
