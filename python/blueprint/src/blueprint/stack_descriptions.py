from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.engine.stack import StackDescription

_STACK_FOLDERS = Path(__file__).with_name("stacks")


def descriptions(directory: Path = _STACK_FOLDERS) -> tuple[StackDescription, ...]:
    return tuple(
        import_module(f"blueprint.stacks.{path.parent.name}.description").description()
        for path in sorted(directory.glob("*/description.py"))
    )
