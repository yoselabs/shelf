from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import code_files
from blueprint.engine import ownership
from blueprint.floor.judge import paths
from blueprint.model_walk import walk_cache
from blueprint.stacks.node import vitest_config
from blueprint.stacks.node.checked_files import job_files
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.stacks.node.settings import resolve_settings

if TYPE_CHECKING:
    from collections.abc import Generator

    from blueprint.stacks.node.settings import ConfigOrigin


@dataclass(frozen=True)
class Suite:
    options: tuple[str, ...]
    required: bool
    coverage_sources: tuple[str, ...]


def _vitest_config_loading(repo: Path, config: ConfigOrigin | None) -> str:
    if config is None:
        return "const original = {};"
    if Path(config.path).name == "package.json":
        data = json.loads((repo / config.path).read_text(encoding="utf-8"))
        return f"const original = {json.dumps(data.get('vitest', {}))};"
    return f"import original from {json.dumps(str(repo / config.path))};"


@contextmanager
def scoped_suite(repo: Path, folder: str, mode: str = "all") -> Generator[Suite]:
    with walk_cache(), _vitest_owned_suite(repo, folder, mode) as suite:
        yield suite


def _vitest_requires_native(repo: Path, config: ConfigOrigin | None) -> bool:
    if config is None:
        return False
    path = repo / config.path
    try:
        data = json.loads(path.read_text(encoding="utf-8")).get("vitest", {}) if path.name == "package.json" else vitest_config.read(path)
    except vitest_config.StaticConfigError:
        return True
    test = data.get("test", {})
    return isinstance(test, dict) and "projects" in test


@contextmanager
def _vitest_owned_suite(repo: Path, folder: str, mode: str) -> Generator[Suite]:
    parts = configured_parts(repo)
    part = next((part for part in parts if part.folder == folder), None)
    if part is None:
        yield Suite(options=(), required=False, coverage_sources=())
        return
    outputs = tuple(f"{output}/" for output in code_files.built(repo))
    files = [path for path in code_files.authored(paths(repo), repo) if not path.startswith(outputs)]
    owned = ownership.owned(part, files, parts)
    sources = job_files(part, "coverage minimum", owned)
    config = resolve_settings(repo, part).configs.get("tests")
    base = repo / (config.base if config else folder)
    if config is not None and _vitest_requires_native(repo, config):
        yield Suite(
            ("--config", str(repo / config.path), "--root", str(base)) + (("--coverage.enabled=false",) if mode != "all" else ()),
            bool(job_files(part, "tests", owned)),
            sources,
        )
        return
    excluded = [os.path.relpath(repo / path, base) for path in sorted(set(files) - set(owned))]
    excluded += [
        os.path.relpath(repo / candidate.folder, base) + "/**"
        for candidate in parts
        if candidate.folder != folder and not (folder.startswith(candidate.folder + "/") or candidate.folder == ".")
    ]
    cache = repo / ".cache/blueprint/vitest" / folder / "suite"
    script = f"""{_vitest_config_loading(repo, config)}
import {{relative, resolve}} from 'node:path';
export default async function(env) {{
 const config = await (typeof original === 'function' ? original(env) : original);
 const test = {{...config.test}};
 const root = resolve({json.dumps(str(base))}, test.root ?? config.root ?? '.');
 const directory = resolve(root, test.dir ?? '.');
 const excluded = {json.dumps(excluded)}.map(path => relative(directory, resolve({json.dumps(str(base))}, path)));
 return {{...config, root, cacheDir: {json.dumps(str(cache))}, test: {{...test, root,
 exclude: [...(test.exclude ?? ['**/node_modules/**','**/.git/**']), ...excluded],
 coverage: {{...test.coverage,
 ...{json.dumps({"enabled": False} if mode != "all" else {})},
 include: {json.dumps([str(repo / path) for path in sources])}.map(path => relative(root, path)),
 reportsDirectory: {json.dumps(str(cache / "coverage"))}}}}}}};
}}
"""
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".mts", prefix=".blueprint-vitest-", dir=cache, encoding="utf-8") as written:
        written.write(script)
        written.flush()
        yield Suite(("--config", written.name), bool(job_files(part, "tests", owned)), sources)
