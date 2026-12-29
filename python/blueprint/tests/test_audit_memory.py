from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import pytest
from blueprint.audit_memory import Answers
from blueprint.model import REGISTRY, Context, Finding, check, passing

from blueprint import runner, status

if TYPE_CHECKING:
    from collections.abc import Iterator

    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_CALLS: Counter[str] = Counter()


@pytest.fixture
def probes() -> Iterator[None]:
    before = list(REGISTRY)
    _CALLS.clear()

    @check("scratch.reads-a", "reads a.txt")
    def reads_a(ctx: Context) -> Finding:
        _CALLS["a"] += 1
        return passing(f"a: {ctx.read('a.txt')}")

    @check("scratch.reads-b", "reads b.txt")
    def reads_b(ctx: Context) -> Finding:
        _CALLS["b"] += 1
        return passing(f"b: {ctx.read('b.txt')}")

    @check("scratch.reads-folder", "looks inside docs/")
    def reads_folder(ctx: Context) -> Finding:
        _CALLS["folder"] += 1
        return passing(f"folder: {sorted(p.name for p in ctx.path('docs').glob('*'))}")

    @check("scratch.reads-tree", "asks git")
    def reads_tree(ctx: Context) -> Finding:
        _CALLS["tree"] += 1
        return passing(f"tree: {ctx.git('ls-files')}")

    yield
    REGISTRY[:] = before


def _rows(found: runner.Run) -> list[tuple[str, str, str]]:
    return [(r.id, r.verdict.name, r.evidence) for r in found.rows]


@pytest.mark.long
def test_only_the_checks_that_read_a_written_file_are_judged_again(repo: Repo, probes: None) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("a.txt", "one")
    repo.write("b.txt", "one")
    repo.commit()
    memory = Answers()
    runner.run(repo.root, env=repo.env, memory=memory)
    first = dict(_CALLS)
    repo.write("a.txt", "two")
    memory.rewind({"a.txt"})
    second = runner.run(repo.root, env=repo.env, memory=memory)
    assert {k: _CALLS[k] - first[k] for k in first} == {"a": 1, "b": 0, "folder": 0, "tree": 1}
    assert memory.reused > 0
    assert _rows(second) == _rows(runner.run(repo.root, env=repo.env))


@pytest.mark.long
def test_a_check_that_looked_into_a_folder_is_judged_again_for_a_file_created_in_it(repo: Repo, probes: None) -> None:
    repo.write("pyproject.toml", PY)
    repo.commit()
    memory = Answers()
    runner.run(repo.root, env=repo.env, memory=memory)
    repo.write("docs/new.md", "x")
    memory.rewind({"docs/new.md"})
    second = runner.run(repo.root, env=repo.env, memory=memory)
    assert _CALLS["folder"] == 2
    assert _rows(second) == _rows(runner.run(repo.root, env=repo.env))


@pytest.mark.long
def test_a_written_state_file_voids_every_answer(repo: Repo, probes: None) -> None:
    repo.write("pyproject.toml", PY)
    repo.commit()
    memory = Answers()
    runner.run(repo.root, env=repo.env, memory=memory)
    memory.rewind({".config/blueprint.toml"})
    runner.run(repo.root, env=repo.env, memory=memory)
    assert memory.reused == 0


@pytest.mark.long
def test_the_whole_registry_agrees_with_a_full_judgment_after_a_write(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.commit()
    memory = Answers()
    runner.run(repo.root, env=repo.env, memory=memory)
    repo.write(".config/mise.toml", '[tools]\nuv = "0.9.0"\n')
    memory.rewind({".config/mise.toml"})
    second = runner.run(repo.root, env=repo.env, memory=memory)
    assert memory.reused > 0
    assert _rows(second) == _rows(runner.run(repo.root, env=repo.env))


@pytest.mark.long
@pytest.mark.slow(budget=45, reason="apply a complete plan before counting the next judgment; loaded Linux measured 32.7 CPU s")
def test_a_plan_that_writes_nothing_judges_once(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()
    calls: list[object] = []
    real = status.audit_run

    def counting(*args: object, **kwargs: object) -> runner.Run:
        calls.append(args)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(status, "audit_run", counting)
    first = status.judged(repo.root, repo.env, audit=False, concern=None)
    status.apply(repo.root, repo.env, status.build(repo.root, repo.env, first.run, first.fixable).digest)
    calls.clear()
    status.judged(repo.root, repo.env, audit=False, concern=None)
    assert len(calls) == 1
