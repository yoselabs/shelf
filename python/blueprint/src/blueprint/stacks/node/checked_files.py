from __future__ import annotations

from dataclasses import replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files
from blueprint.config_at import files_under, reaches
from blueprint.engine import ownership
from blueprint.floor.judge import paths
from blueprint.stacks.node.design_rules.node_sources import is_config
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.tools.typescript_config import Programs

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.engine.ownership import Part
    from blueprint.findings import Found


def is_job_test(part: Part, path: str) -> bool:
    file = PurePosixPath(path).relative_to(part.folder)
    return bool({"test", "tests", "__tests__", "e2e"}.intersection(file.parts)) or file.stem.endswith((".test", ".spec"))


def job_files(part: Part, job: str, files: tuple[str, ...]) -> tuple[str, ...]:
    if job not in {"tests", "coverage minimum"}:
        return tuple(sorted(files))
    sources = [
        path
        for path in files
        if PurePosixPath(path).suffix in {".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs", ".vue", ".svelte"}
        and not PurePosixPath(path).stem.endswith(".d")
        and not is_config(path)
    ]
    return tuple(sorted(path for path in sources if is_job_test(part, path) == (job == "tests")))


def checked_files(repo: Path, part: Part, job: str) -> tuple[str, ...]:
    parts = configured_parts(repo)
    parts = parts if part in parts else (*parts, part)
    outputs = tuple(f"{folder}/" for folder in code_files.built(repo))
    files = [path for path in code_files.authored(paths(repo), repo) if not path.startswith(outputs)]
    owned = tuple(path for path in ownership.owned(part, files, parts) if (repo / path).is_file())
    if job == "tests":
        return vitest_files(repo, part, owned)
    if job != "types":
        return job_files(part, job, owned)
    config = resolve_settings(repo, part).configs.get(job)
    if config is None or config.origin != "local":
        return ()

    def read(name: str) -> str | None:
        path = repo / name
        return path.read_text(encoding="utf-8") if path.is_file() else None

    programs = Programs(files_under(repo, ".", ("",)), read, reaches)
    covered = programs.checked(config.path, build=False, resolve=True)
    return tuple(sorted(set(owned) & covered))


def routed(found: Found, files: tuple[str, ...]) -> Found:
    owned = set(files)
    return replace(
        found,
        lines={key: lines for key, lines in found.lines.items() if key[1] in owned or key[0].endswith(":config")},
    ).judging(files)


def vitest_files(repo: Path, part: Part, owned: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        path
        for path in job_files(part, "tests", owned)
        if (repo / path).is_file()
        and (
            PurePosixPath(path).stem.endswith((".test", ".spec"))
            or "__tests__" in PurePosixPath(path).parts
            or "vitest" in (repo / path).read_text(encoding="utf-8")
        )
        and "@playwright/test" not in (repo / path).read_text(encoding="utf-8")
    )
