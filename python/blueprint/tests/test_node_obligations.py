from __future__ import annotations

import json
import multiprocessing
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.checkpoints import listing
from blueprint.engine.ownership import Part
from blueprint.gate_graph import Gate, Recipe
from blueprint.gate_step import Step
from blueprint.part_checks import JOBS, lines, report
from blueprint.runner import run
from blueprint.stacks.node import obligation_evidence
from blueprint.stacks.node.obligation_evidence import embedded_evidence, execution_evidence
from blueprint.stacks.node.testing import node_workspace
from blueprint.testing import run_exception_cli
from hypothesis import given, settings
from hypothesis import strategies as st

from blueprint import render

if TYPE_CHECKING:
    from blueprint.tally import Row
    from blueprint.testing import Repo

_TODAY = date(2027, 1, 2)
_PARTS = ("backend", "frontend", "frontend/e2e")
_IDS = dict(zip(JOBS, ("lint", "types", "tests", "coverage-minimum", "architecture", "unused-code"), strict=True))
_GRAPH_NAMES = ("check", "check-all", "a", "b", "c")
_REACHABILITY_LIMIT = 0.1


@pytest.mark.parametrize("loss", ["none", "check", "check-all", "all-argument", "coverage"])
def test_embedded_scripts_owe_only_reachable_lint(repo: Repo, loss: str) -> None:
    repo.write(".config/blueprint.toml", "[gate]\nrelease-gate = true\n")
    repo.declare_module("scripts")
    repo.write("scripts/app.js", "export const value = 1;\n")
    render.write(repo.root)
    path = repo.root / ".config/blueprint/base.just"
    text = path.read_text()
    if loss in {"check", "check-all"}:
        name = "js-lint" if loss == "check" else "js-lint-all"
        assert f'"{name}"' in text
        text = text.replace(f'"{name}"', "")
        path.write_text(text)
    if loss == "all-argument":
        path = repo.root / ".config/blueprint/js.just"
        path.write_text(path.read_text().replace('(js-lint "all")', "js-lint"))
    if loss == "coverage":
        repo.write("scripts/biome.json", "{}\n")
        repo.write("scripts/pnpm-lock.yaml", "")
    rows = _owed_rows(repo)
    assert [(row.project, row.id, row.verdict.is_bad) for row in rows] == [
        ("scripts", "stack.node.obligation.embedded-script-lint", loss != "none")
    ], [(row.evidence, row.verdict) for row in rows]
    assert [(row.job, row.state) for row in report(repo.root)] == [("embedded-script-lint", "in place" if loss == "none" else "missing")]


@pytest.mark.parametrize("manifest", ["scripts/package.json", "package.json"])
def test_a_declared_script_part_with_an_owning_manifest_owes_all_six(repo: Repo, manifest: str) -> None:
    repo.declare_module("scripts")
    repo.write("scripts/app.js", "export const value = 1;\n")
    repo.write(manifest, '{"name":"owner"}\n')
    if manifest == "package.json":
        repo.write("pnpm-workspace.yaml", "packages: ['scripts']\n")
    rows = [row for row in report(repo.root) if row.part.folder == "scripts"]
    assert [row.job for row in rows] == list(JOBS)


def test_deleted_tracked_files_are_not_owed_type_coverage(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write("frontend/src/retired.d.ts", "export {};\n")
    repo.commit()
    (repo.root / "frontend/src/retired.d.ts").unlink()
    row = next(row for row in report(repo.root) if row.part.folder == "frontend" and row.job == "types")
    assert row.state == "in place", row.evidence


def _owed_rows(repo: Repo, today: date = _TODAY) -> list[Row]:
    return [row for row in run(repo.root, concern="stack", today=today, env=repo.env).rows if ".obligation." in row.id]


def _prepared_obligations(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write(".config/blueprint.toml", "[gate]\nrelease-gate = true\n")
    render.write(repo.root)


@pytest.mark.parametrize("folder", _PARTS)
@pytest.mark.parametrize("job", JOBS)
def test_every_missing_owed_job_is_red_under_its_part(repo: Repo, folder: str, job: str) -> None:
    _prepared_obligations(repo)
    configs = dict(
        zip(
            JOBS,
            ("biome.json", "tsconfig.json", "vitest.config.ts", "vitest.config.ts", ".dependency-cruiser.cjs", "knip.json"),
            strict=True,
        )
    )
    if job == "tests":
        package = repo.root / "package.json"
        package.write_text(package.read_text().replace('"vitest":"5.1.2",', ""))
        (repo.root / folder / "vitest.config.ts").unlink()
        if folder == "frontend":
            (repo.root / folder / "vite.config.ts").unlink()
    else:
        (repo.root / folder / configs[job]).unlink()
    rows = [row for row in _owed_rows(repo) if row.id == f"stack.node.obligation.{_IDS[job]}"]
    assert [(row.project, row.verdict.is_bad) for row in rows] == [(part, part == folder) for part in _PARTS]


@pytest.mark.parametrize(
    ("folder", "slot", "job", "loss"),
    [
        ("backend", "arch", "architecture", "recipe"),
        ("frontend", "test-all", "coverage minimum", "coverage"),
        ("frontend", "test-all", "coverage minimum", "full-run"),
        ("frontend", "test-all", "coverage minimum", "recipe"),
        ("frontend/e2e", "types", "types", "recipe"),
    ],
)
def test_historical_step_loss_is_red_under_its_part(repo: Repo, folder: str, slot: str, job: str, loss: str) -> None:
    _prepared_obligations(repo)
    name = folder.rsplit("/", 1)[-1]
    path = repo.root / f".config/blueprint/modules/{name}.just"
    text = path.read_text()
    if loss != "recipe":
        text = text.replace(" --coverage" if loss == "coverage" else " --all", "")
    else:
        text = text.replace(f"\n{slot}: install", f"\nlost-{slot}: install")
        base = repo.root / ".config/blueprint/base.just"
        base.write_text(base.read_text().replace(f'"{name}::{slot}"', ""))
    path.write_text(text)
    rows = [row for row in _owed_rows(repo) if row.id == f"stack.node.obligation.{_IDS[job]}"]
    assert [(row.project, row.verdict.is_bad) for row in rows] == [(part, part == folder) for part in _PARTS]


@pytest.mark.parametrize("program", ['{"include":["absent/**/*.ts"]}', '{"extends":"./missing.json"}'])
def test_threshold_loss_and_an_omitted_e2e_type_program_are_red(repo: Repo, program: str) -> None:
    _prepared_obligations(repo)
    repo.write("frontend/vitest.config.ts", 'export default {test:{coverage:{provider:"v8"}}};\n')
    repo.write("frontend/e2e/tsconfig.json", program + "\n")
    rows = _owed_rows(repo)
    assert {(row.project, row.id) for row in rows if row.verdict.is_bad} == {
        ("frontend", "stack.node.obligation.coverage-minimum"),
        ("frontend/e2e", "stack.node.obligation.types"),
    }


@pytest.mark.parametrize("disposition", ["pending", "confirmed", "expired", "altered", "wrong-project", "no-project", "wrong-job"])
@pytest.mark.parametrize("job", ["architecture", "embedded-script-lint"])
def test_only_a_confirmed_project_and_job_exception_excuses_it(repo: Repo, disposition: str, job: str) -> None:
    folder = "backend" if job == "architecture" else "scripts"
    if job == "architecture":
        _prepared_obligations(repo)
        (repo.root / "backend/.dependency-cruiser.cjs").unlink()
    else:
        repo.write(".config/blueprint.toml", "[gate]\nrelease-gate = true\n")
        repo.write("frontend/package.json", '{"name":"frontend"}\n')
        repo.declare_module(folder)
        repo.write("scripts/app.js", "export {};\n")
    words = [
        "add",
        "override",
        "stack.node.obligation.types" if disposition == "wrong-job" else f"stack.node.obligation.{job}",
        "--expires",
        "2027-01-03",
        "--reason",
        "not needed here",
    ]
    if disposition != "no-project":
        words.extend(["--project", "frontend" if disposition == "wrong-project" else folder])
    added = run_exception_cli(repo.root, words, _TODAY)
    assert added.returncode == 0, added.stderr
    identifier = added.stdout.split(":", 1)[0]
    if disposition != "pending":
        confirmed = run_exception_cli(repo.root, ["yes", identifier, "--said", "Yes, excuse this part's architecture"], _TODAY)
        assert confirmed.returncode == 0, confirmed.stderr
    if disposition == "altered":
        path = repo.root / ".config/blueprint.toml"
        path.write_text(path.read_text().replace("expires = 2027-01-03", "expires = 2027-01-05"))
    today = date(2027, 1, 4) if disposition == "expired" else _TODAY
    row = next(row for row in _owed_rows(repo, today) if row.id == f"stack.node.obligation.{job}" and row.project == folder)
    assert row.verdict.is_bad == (disposition != "confirmed")
    assert row.excused == ("override" if disposition == "confirmed" else "")
    displayed = next(line for line in lines(repo.root, today=today) if line.startswith(f"{folder} node {job}:"))
    assert ("not applying" in displayed) == (disposition == "confirmed")
    if disposition == "confirmed":
        assert row.judged is not None
        assert next(row for row in report(repo.root) if row.part.folder == folder and row.job == job).state == "missing"
        if job == "architecture":
            repo.write("backend/.dependency-cruiser.cjs", "module.exports={};\n")
        else:
            render.write(repo.root)
        assert any("is dead" in notice for notice in run(repo.root, concern="stack", today=_TODAY, env=repo.env).notices)


def test_python_remains_old_way(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname="app"\n')
    assert any(row.state != "in place" for row in report(repo.root))
    assert _owed_rows(repo) == []


def test_a_waiver_cannot_replace_a_project_job_override(repo: Repo) -> None:
    _prepared_obligations(repo)
    (repo.root / "backend/.dependency-cruiser.cjs").unlink()
    added = run_exception_cli(
        repo.root,
        ["add", "waiver", "stack.node.obligation.architecture", "--project", "backend", "--until", "2027-01-03", "--reason", "later"],
        _TODAY,
    )
    assert added.returncode == 0, added.stderr
    identifier = added.stdout.split(":", 1)[0]
    assert run_exception_cli(repo.root, ["yes", identifier, "--said", "Yes, later"], _TODAY).returncode == 0
    assert next(row for row in _owed_rows(repo) if row.project == "backend" and row.id.endswith(".architecture")).verdict.is_bad


def test_a_deep_part_exception_names_a_valid_project(repo: Repo) -> None:
    _prepared_obligations(repo)
    folder = "frontend/e2e/nested"
    repo.write(f"{folder}/package.json", '{"name":"nested"}\n')
    added = run_exception_cli(
        repo.root,
        ["add", "override", "stack.node.obligation.lint", "--project", folder, "--expires", "2027-01-03", "--reason", "not needed"],
        _TODAY,
    )
    assert added.returncode == 0, added.stderr
    identifier = added.stdout.split(":", 1)[0]
    assert run_exception_cli(repo.root, ["yes", identifier, "--said", "Yes, excuse this part's lint"], _TODAY).returncode == 0
    result = run(repo.root, concern="stack", today=_TODAY, env=repo.env)
    assert not any("not a project" in problem for problem in result.problems)
    row = next(row for row in result.rows if row.project == folder and row.id == "stack.node.obligation.lint")
    assert not row.verdict.is_bad
    assert row.excused == "override"


def test_a_root_part_with_source_keeps_its_children_independently_checked(repo: Repo) -> None:
    _prepared_obligations(repo)
    repo.write("src/root.ts", "export const root = 1;\n")
    manifest = repo.root / "package.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "name": "root"}))
    render.write(repo.root)
    rows = _owed_rows(repo)
    assert {row.project for row in rows} == {".", *_PARTS}
    assert all(not row.verdict.is_bad for row in rows if row.project != ".")
    assert any(row.verdict.is_bad for row in rows if row.project == ".")


def test_obligations_are_listed_and_only_duplicate_aggregate_verdicts_are_replaced() -> None:
    ids = {row.id for row in listing()}
    assert {f"stack.node.obligation.{slot}" for slot in _IDS.values()} <= ids
    assert "stack.node.dependencies" not in ids
    assert {
        f"stack.node.{role}"
        for role in ("linter", "types", "tests", "coverage", "architecture", "formatter", "toolchain", "hooks", "dep-audit")
    } <= ids


@settings(derandomize=True, max_examples=40, deadline=None)
@given(
    st.dictionaries(st.sampled_from(_GRAPH_NAMES), st.lists(st.sampled_from((*_GRAPH_NAMES, "absent")), max_size=8)),
    st.sampled_from((*_GRAPH_NAMES, "absent")),
)
def test_execution_evidence_terminates_on_cycles_and_preserves_reachability(edges: dict[str, list[str]], target: str) -> None:
    def verify() -> None:
        gate = Gate("justfile", "", {name: Recipe(tuple(neighbours), "") for name, neighbours in edges.items()})
        reachable = {"check", "check-all"} & edges.keys()
        for _ in range(len(edges)):
            reachable |= {child for name in tuple(reachable) for child in edges[name] if child in edges}
        evidence = execution_evidence(gate, Step(target), "lint")
        assert (evidence is None) == (target in reachable)
        reversed_gate = Gate("justfile", "", dict(reversed(list(gate.recipes.items()))))
        assert execution_evidence(reversed_gate, Step(target), "lint") == evidence

    process = multiprocessing.get_context("fork").Process(target=verify)
    process.start()
    try:
        process.join(_REACHABILITY_LIMIT)
        assert not process.is_alive(), "execution_evidence did not terminate within its hard process limit"
        assert process.exitcode == 0
    finally:
        if process.is_alive():
            process.kill()
            process.join()
        process.close()


@settings(derandomize=True, max_examples=40, deadline=None)
@given(
    st.dictionaries(
        st.sampled_from((*_GRAPH_NAMES, "js-lint", "js-lint-all")),
        st.lists(st.sampled_from((*_GRAPH_NAMES, "js-lint", "js-lint-all")), max_size=8),
    )
)
def test_embedded_evidence_terminates_and_requires_both_gate_paths(edges: dict[str, list[str]]) -> None:
    def verify() -> None:
        recipes = {
            name: Recipe(tuple(children), "blueprint gate js-lint", calls=(("js-lint", ("all",)),)) for name, children in edges.items()
        }
        gate = Gate("justfile", "", recipes)
        expected = True
        for start, target in (("check", "js-lint"), ("check-all", "js-lint-all")):
            reached = {start} & edges.keys()
            for _ in range(len(edges)):
                reached |= {child for name in tuple(reached) for child in edges[name] if child in edges}
            expected &= target in reached

        def execution_gate(_repo: Path) -> Gate:
            return gate

        def checked_files(_repo: Path, _part: Part, _job: str) -> tuple[str, ...]:
            return ("scripts/app.js",)

        def loose_from(_repo: Path, files: list[str]) -> list[str]:
            return files

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(obligation_evidence, "execution_gate", execution_gate)
            patch.setattr(obligation_evidence, "checked_files", checked_files)
            patch.setattr(obligation_evidence.gate_js, "loose_from", loose_from)
            result = embedded_evidence(Path("/repo"), Part("scripts", "node", ""))
        assert (result.state == "in place") == expected

    process = multiprocessing.get_context("fork").Process(target=verify)
    process.start()
    try:
        process.join(_REACHABILITY_LIMIT)
        assert not process.is_alive(), "embedded_evidence did not terminate within its hard process limit"
        assert process.exitcode == 0
    finally:
        if process.is_alive():
            process.kill()
            process.join()
        process.close()


def test_render_supplies_the_whole_gate_owed_by_embedded_scripts(repo: Repo) -> None:
    repo.declare_module("scripts")
    repo.write("scripts/app.js", "export const value = 1;\n")
    render.write(repo.root)
    assert embedded_evidence(repo.root, Part("scripts", "node", "")).state == "in place"


@pytest.mark.parametrize("job", ["tests", "coverage-minimum"])
@pytest.mark.parametrize("disposition", ["pending", "confirmed", "wrong-project", "wrong-job"])
def test_empty_part_needs_its_owners_confirmed_project_job_override(repo: Repo, job: str, disposition: str) -> None:
    _prepared_obligations(repo)
    (repo.root / "frontend/e2e/src/value.test.ts").unlink()
    added = run_exception_cli(
        repo.root,
        [
            "add",
            "override",
            "stack.node.obligation.types" if disposition == "wrong-job" else f"stack.node.obligation.{job}",
            "--project",
            "frontend" if disposition == "wrong-project" else "frontend/e2e",
            "--expires",
            "2027-01-03",
            "--reason",
            "this project uses browser tests",
        ],
        _TODAY,
    )
    assert added.returncode == 0, added.stderr
    identifier = added.stdout.split(":", 1)[0]
    if disposition != "pending":
        confirmed = run_exception_cli(repo.root, ["yes", identifier, "--said", "Yes, excuse this project's job"], _TODAY)
        assert confirmed.returncode == 0, confirmed.stderr
    row = next(row for row in _owed_rows(repo) if row.project == "frontend/e2e" and row.id == f"stack.node.obligation.{job}")
    assert row.verdict.is_bad == (disposition != "confirmed")
    assert row.excused == ("override" if disposition == "confirmed" else "")
    assert "no test files in this part" in row.evidence
