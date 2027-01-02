from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint import own_recipes, stack_descriptions
from blueprint.parts_folder import FOLDER
from blueprint.profile import load_state

if TYPE_CHECKING:
    from collections.abc import Iterable


def module_name(folder: str) -> str:
    return PurePosixPath(folder).name.lstrip(".")


def _recipe_names(text: str) -> set[str]:
    return set(re.findall(r"(?m)^@?([\w-]+)(?:[ \t]+[^:\n]*)?:(?!=)", text)) | set(re.findall(r"(?m)^alias\s+([\w-]+)", text))


def names(repo: Path, folders: Iterable[str]) -> dict[str, str]:
    paths = sorted(set(folders) - {"."})
    text = own_recipes.own_recipe_text(repo)
    taken = _recipe_names(text)
    taken.update(re.findall(r"(?m)^(?:alias|mod\??)\s+([\w-]+)", text))
    taken.update(_recipe_names((Path(__file__).with_name("just") / "base.just").read_text()))
    for path in sorted((repo / FOLDER).glob("*.just")):
        if path.is_file():
            taken.update(_recipe_names(path.read_text()))
    counts = Counter(module_name(path) for path in paths)
    found = {path: module_name(path) for path in paths if counts[module_name(path)] == 1 and module_name(path) not in taken}
    taken.update(found.values())
    for path in paths:
        if path in found:
            continue
        segments = PurePosixPath(path).parts
        candidates = ["-".join(segments[-length:]).lstrip(".") for length in range(2, len(segments) + 1)]
        base = candidates[-1] if candidates else module_name(path)
        name = next((candidate for candidate in candidates if candidate not in taken), "")
        index = 2
        while not name:
            candidate = f"{base}-{index}"
            if candidate not in taken:
                name = candidate
            index += 1
        found[path] = name
        taken.add(name)
    return found


def resolved(repo: Path) -> dict[str, str]:
    languages = {marker.language for stack in stack_descriptions.descriptions() for marker in stack.project_files}
    folders = [part.folder for language in sorted(languages) for part in stack_descriptions.parts(repo, language)]
    return names(repo, [*folders, *(m.path for m in load_state(repo).modules)])


def module_body_path(folder: str, name: str = "") -> str:
    return f"{FOLDER}/modules/{name or module_name(folder)}.just"


def module_justfile(folder: str) -> str:
    return f"{folder}/mod.just"


def module_import(folder: str, name: str = "") -> str:
    return f"import '{os.path.relpath(module_body_path(folder, name), folder)}'"
