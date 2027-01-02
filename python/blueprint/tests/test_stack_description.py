from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.engine.ownership import Part, ProjectFile
from blueprint.engine.stack import JobEvidence, StackDescription, describe
from blueprint.gate_step import Step
from blueprint.part_checks import report

from blueprint import engine

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.testing import Repo


def test_a_synthetic_stack_supplies_discovery_jobs_steps_and_settings(repo: Repo) -> None:
    repo.write("app/project.fake", "runtime\n")

    def plan(root: Path, part: Part, parts: tuple[Part, ...]) -> tuple[Step, ...]:
        assert root == repo.root
        assert parts == (part,)
        return (Step("verify", owner=part.folder),)

    def settings(root: Path, part: Part) -> Mapping[str, str]:
        return {"config": str(root / part.folder / "settings.fake")}

    def inspect(root: Path, part: Part, steps: tuple[Step, ...]) -> JobEvidence:
        return JobEvidence("in place", steps[0].name, part.folder)

    stack = StackDescription((ProjectFile("fake", "project.fake"),), lambda _: {}, {"lint": inspect}, plan, settings)
    [view] = describe(repo.root, stack)
    assert view.part == Part("app", "fake", "")
    assert view.steps == (Step("verify", owner="app"),)
    assert view.settings == {"config": str(repo.root / "app/settings.fake")}
    [row] = report(repo.root, descriptions=(stack,))
    assert (row.part, row.job, row.state, row.evidence) == (view.part, "lint", "in place", "verify")


def test_engine_imports_no_stacks() -> None:
    assert engine.__file__ is not None
    imports = {
        imported
        for path in Path(engine.__file__).parent.glob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        for imported in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    assert not any(name == "blueprint.stacks" or name.startswith("blueprint.stacks.") for name in imports)


def test_generic_stack_imports_stay_within_the_existing_boundary() -> None:
    assert engine.__file__ is not None
    root = Path(engine.__file__).parent.parent
    statements = {
        path: sum(
            (isinstance(node, ast.ImportFrom) and node.module is not None and node.module.startswith("blueprint.stacks"))
            or (isinstance(node, ast.Import) and any(alias.name.startswith("blueprint.stacks") for alias in node.names))
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        )
        for path in root.rglob("*.py")
        if not path.is_relative_to(root / "stacks")
    }
    assert len([count for count in statements.values() if count]) <= 43
    assert sum(statements.values()) <= 67
