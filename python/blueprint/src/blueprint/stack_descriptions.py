from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.engine import ownership
from blueprint.profile import load_state

if TYPE_CHECKING:
    from blueprint.engine.stack import StackDescription

_STACK_FOLDERS = Path(__file__).with_name("stacks")


def descriptions(directory: Path = _STACK_FOLDERS) -> tuple[StackDescription, ...]:
    return tuple(
        import_module(f"blueprint.stacks.{path.parent.name}.description").description()
        for path in sorted(directory.glob("*/description.py"))
    )


def parts(repo: Path, language: str) -> tuple[ownership.Part, ...]:
    state = load_state(repo)
    declared = tuple(ownership.Part(module.path, module.stack, "") for module in state.modules if module.stack == language)
    return tuple(
        part
        for stack in descriptions()
        if (markers := tuple(marker for marker in stack.project_files if marker.language == language))
        for part in ownership.parts(repo, markers, stack.workspace_reader, state.skip, declared)
    )
