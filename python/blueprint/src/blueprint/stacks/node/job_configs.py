from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from typing import TYPE_CHECKING

from blueprint.config_at import read_jsonc
from blueprint.engine.ownership import Part
from blueprint.stacks.node.settings import resolve_settings

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from blueprint.stacks.node.settings import ConfigOrigin


def _job_config_import(repo: Path, config: ConfigOrigin, name: str) -> str:
    path = repo / config.path
    if path.name == "package.json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return f"const {name} = {json.dumps(data.get('knip', {}))};"
    if path.suffix in {".json", ".jsonc"}:
        return f"const {name} = {json.dumps(read_jsonc(path))};"
    return f"import {name} from {json.dumps(str(path))};"


@contextmanager
def knip_config(repo: Path, part: Part, parts: tuple[Part, ...]) -> Generator[str]:
    if not part.workspace and not any(candidate.workspace == part.folder for candidate in parts):
        config = resolve_settings(repo, part).configs.get("unused code")
        if config is not None:
            yield str(repo / config.path)
            return
    base = repo / (part.workspace or part.folder)
    imports: list[str] = []
    members: list[str] = []
    for number, candidate in enumerate(parts):
        if repo / candidate.folder == base:
            continue
        if (candidate.workspace or candidate.folder) != (part.workspace or part.folder):
            continue
        config = resolve_settings(repo, candidate).configs.get("unused code")
        if config is None or config.origin != "local":
            continue
        name = f"config{number}"
        imports.append(_job_config_import(repo, config, name))
        members.append(f"{json.dumps(os.path.relpath(repo / candidate.folder, base))}: {name}")
    shared = resolve_settings(repo, Part(part.workspace or part.folder, part.language, "")).configs.get("unused code")
    if shared is not None:
        imports.append(_job_config_import(repo, shared, "shared"))
    else:
        imports.append("const shared = {};")
    text = "\n".join(imports) + "\nexport default {...shared, workspaces: {...shared.workspaces, " + ",".join(members) + "}};\n"
    cache = repo / ".cache/blueprint/knip" / (part.workspace or part.folder)
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".ts", prefix=".blueprint-knip-", dir=cache, encoding="utf-8") as written:
        written.write(text)
        written.flush()
        yield written.name
