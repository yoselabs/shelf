from __future__ import annotations

import os
from pathlib import PurePosixPath

from blueprint.parts_folder import FOLDER


def module_name(folder: str) -> str:
    return PurePosixPath(folder).name.lstrip(".")


def module_body_path(folder: str) -> str:
    return f"{FOLDER}/modules/{module_name(folder)}.just"


def module_justfile(folder: str) -> str:
    return f"{folder}/mod.just"


def module_import(folder: str) -> str:
    return f"import '{os.path.relpath(module_body_path(folder), folder)}'"
