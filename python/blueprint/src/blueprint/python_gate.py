from __future__ import annotations

import re
import tomllib
from dataclasses import replace
from typing import TYPE_CHECKING

from blueprint import gate_inputs, gate_py
from blueprint.gate_step import Step
from blueprint.parts_folder import FOLDER
from blueprint.projects import python_tool_only, roots
from blueprint.tools import importlinter
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from pathlib import Path

_STEPS = frozenset({"lint-changed", "typecheck", "deps", "test", "stdlib-shadow", "dep-audit", "arch"})


def folders(repo: Path, skip: tuple[str, ...] = ()) -> list[str]:
    found = roots(repo, skip)
    return [root.folder for root in found if root.language == uv_tool.LANGUAGE and not python_tool_only(repo, root, found)]


def name(step: str, index: int) -> str:
    return f"{uv_tool.LANGUAGE}-{index}-{step}" if index > 1 else step


def architecture(repo: Path, folder: str) -> bool:
    manifest = repo / folder / uv_tool.PROJECT
    return (repo / folder / importlinter.FILE).is_file() or importlinter.SECTION in tomllib.loads(manifest.read_text()).get("tool", {})


def steps(repo: Path, primary: list[Step], skip: tuple[str, ...]) -> list[Step]:
    found = folders(repo, skip)
    if len(found) <= 1:
        return primary
    python = [step for step in primary if step.owner == found[0] and step.name in _STEPS - {"arch"}]
    extra = [
        replace(
            step,
            name=name(step.name, index),
            owner=folder,
            whole=replace(step.whole, name=name(step.whole.name, index)) if step.whole else None,
        )
        for index, folder in enumerate(found[1:], 2)
        for step in [*python, *([Step("arch")] if architecture(repo, folder) else [])]
    ]
    return [*primary, *extra]


def part_path(index: int) -> str:
    return f"{FOLDER}/{uv_tool.LANGUAGE}-{index}.just"


def template(repo: Path, folder: str, index: int, templates: Path) -> str:
    text = (templates / f"{uv_tool.LANGUAGE}.just").read_text()
    if architecture(repo, folder):
        text += "\n" + (templates / f"{uv_tool.LANGUAGE}_arch.just").read_text()
    text = gate_py.python_template(text, repo / folder)
    if index <= 1:
        return text
    names: list[str] = re.findall(r"(?m)^([\w-]+)(?:[ \t]+[^:\n]*)?:(?!=)", text)
    for recipe in sorted(names, key=len, reverse=True):
        renamed = name(recipe, index)
        text = re.sub(rf"(?m)^{re.escape(recipe)}(?=[: \t])", renamed, text)
        text = text.replace(f"({recipe} ", f"({renamed} ")
    text = re.sub(r"(?m)^export HYPOTHESIS_STORAGE_DIRECTORY :=.*\n", "", text)
    return text.replace("@PY@", folder)


def standard(step: Step) -> Step:
    original = gate_py.root_step_name(step.name)
    return replace(gate_inputs.standard(replace(step, name=original)), name=step.name)
