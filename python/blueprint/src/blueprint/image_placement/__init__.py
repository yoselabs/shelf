from __future__ import annotations

import json
import posixpath
import re
import shlex
import subprocess
from fnmatch import fnmatch
from pathlib import Path

from blueprint import compose_model, config, config_at, exception_records, projects
from blueprint.errors import BlueprintError
from blueprint.recipes.check_dockerfile_pins import ARG, NAME, logical_lines, substitute


def tracked_files(repo: Path) -> list[str]:
    return sorted(set(config_at.git_lines(repo, "ls-files", "-z", "--cached")))


def dockerfiles(repo: Path) -> list[str]:
    return [p for p in tracked_files(repo) if NAME.search(p) and not p.endswith(".dockerignore") and (repo / p).is_file()]


def placement_candidates(paths: list[str]) -> list[str]:
    return [name for name in paths if Path(name).parent.as_posix() in {".", "deploy"}]


def documents(repo: Path) -> dict[str, compose_model.Document]:
    paths = [p for p in tracked_files(repo) if re.search(r"compose[^/]*\.ya?ml$", p) and (repo / p).is_file()]
    return compose_model.parse(repo, paths)


def _placement_copy(body: str) -> list[str]:
    if re.search(r"(?:^|\s)--from(?:=|\s)", body):
        return []
    body = re.sub(r"^(?:--\S+\s+)+", "", body)
    values = json.loads(body) if body.startswith("[") else shlex.split(body)
    if not isinstance(values, list):
        return []
    return [str(v) for v in values[:-1] if "://" not in str(v) and not str(v).startswith("git@")]


def _placement_binds(body: str) -> list[str]:
    found = []
    for raw in re.findall(r"--mount=([^\s]+)", body):
        options = dict(part.split("=", 1) for part in raw.split(",") if "=" in part)
        if options.get("type", "bind") == "bind" and "from" not in options:
            found.append(options.get("source", options.get("src", ".")))
    return found


def sources(path: Path) -> tuple[list[str], list[str], list[str]]:
    copied: list[str] = []
    added: list[str] = []
    bound: list[str] = []
    args: dict[str, str] = {}
    for _, line in logical_lines(path.read_text(encoding="utf-8")):
        if match := ARG.match(line):
            if match[2] is not None:
                args[match[1]] = match[2].strip("\"'")
            continue
        op, body = [*line.split(maxsplit=1), ""][:2]
        if op.upper() == "COPY":
            copied.extend(substitute(s, args)[0].removeprefix("/") for s in _placement_copy(body))
        elif op.upper() == "ADD":
            added.extend(substitute(s, args)[0].removeprefix("/") for s in _placement_copy(body))
        elif op.upper() == "RUN":
            bound.extend(substitute(s, args)[0].removeprefix("/") for s in _placement_binds(body))
    return copied, added, bound


def _placement_exists(folder: Path, source: str) -> bool:
    if "$" in source or ".." in Path(source).parts:
        return False
    if not any(c in source for c in "*?["):
        return (folder / source).exists()
    return next(folder.glob(source), None) is not None


def _placement_compose_context(repo: Path, dockerfile: str, docs: dict[str, compose_model.Document]) -> str | None:
    contexts: set[str] = set()
    for name, doc in docs.items():
        for value in compose_model.table(doc.get("services")).values():
            service = compose_model.table(value)
            selected = compose_model.build(repo, name, service)
            if selected and selected[0] == (repo / dockerfile).resolve():
                spec = service.get("build")
                options = compose_model.table(spec)
                raw = options.get("context", ".") if options else spec
                resolved = ((repo / name).parent / str(raw)).resolve()
                if not resolved.is_relative_to(repo.resolve()):
                    message = f"{name}: build context leaves the repository"
                    raise ValueError(message)
                contexts.add(resolved.relative_to(repo.resolve()).as_posix())
    if len(contexts) > 1:
        message = f"{dockerfile}: Compose names several build contexts: {', '.join(sorted(contexts))}"
        raise ValueError(message)
    return next(iter(contexts), None)


def context(repo: Path, dockerfile: str, docs: dict[str, compose_model.Document] | None = None, source: Path | None = None) -> str:
    if selected := _placement_compose_context(repo, dockerfile, documents(repo) if docs is None else docs):
        return selected
    entry = config.state(repo)[0].image
    if entry.dockerfile == dockerfile and entry.context:
        return entry.context
    if dockerfile.startswith("deploy/"):
        return "."
    folder = Path(dockerfile).parent.as_posix()
    copied, _, _ = sources(source or repo / dockerfile)
    if all(_placement_exists(repo / folder, s) for s in copied):
        return folder
    return "." if all(_placement_exists(repo, s) for s in copied) else folder


def _placement_source_owners(relative: Path, folders: set[str]) -> list[tuple[str, bool]]:
    enclosing = [folder for folder in folders if relative.is_relative_to(Path(folder))]
    mapped = {max(enclosing, key=lambda f: len(Path(f).parts))} if enclosing else set()
    mapped.update(folder for folder in folders if Path(folder).is_relative_to(relative))
    found = []
    for folder in mapped:
        if folder == "." and relative.parts and relative.parts[0] in {"deploy", ".config", ".github"}:
            continue
        project = Path(folder)
        tail = relative.relative_to(project) if relative.is_relative_to(project) else relative
        found.append((folder, bool({"dist", "build", "out"} & set(tail.parts))))
    return found


def project_folders(repo: Path) -> set[str]:
    workspace_roots = {r.folder for r in projects.roots(repo) if r.workspace}
    return {p.folder for p in projects.discover(repo) if p.folder not in workspace_roots}


def owners(repo: Path, dockerfile: str, docs: dict[str, compose_model.Document] | None = None) -> tuple[str, ...]:
    path = repo / dockerfile
    copied, added, bound = sources(path)
    context_folder = context(repo, dockerfile, docs)
    folders = project_folders(repo)
    candidates: dict[str, list[bool]] = {}
    for source in (*copied, *added, *bound):
        if "$" in source or ".." in Path(source).parts:
            continue
        relative = Path(posixpath.normpath(posixpath.join(context_folder, source)))
        for folder, output in _placement_source_owners(relative, folders):
            candidates.setdefault(folder, []).append(output)
    if any(not all(outputs) for outputs in candidates.values()):
        candidates = {folder: outputs for folder, outputs in candidates.items() if not all(outputs)}
    return tuple(sorted(candidates))


def approval_block(repo: Path, dockerfile: str) -> str:
    if config.state(repo)[0].image.dockerfile == dockerfile:
        return f"{dockerfile}: [image] records the owner's approval; kept. Record new paths with blueprint image yes --said <owner words>"
    for record in exception_records.records(exception_records.documents(repo)):
        for key in ("scope", "file"):
            scope = str(record.data.get(key, ""))
            if scope and fnmatch(dockerfile, scope.split(":", 1)[0].removeprefix("./")):
                return (
                    f"{dockerfile}: {record.kind} {record.id} names this path; kept. "
                    'Record the new scope with blueprint exception add and blueprint exception yes <new-id> --said "<owner words>"'
                )
    return ""


def findings(repo: Path) -> list[tuple[str, str]]:
    paths = placement_candidates(dockerfiles(repo))
    if not paths:
        return []
    try:
        docs = documents(repo)
    except (OSError, ValueError, subprocess.SubprocessError, BlueprintError) as error:
        return [(f"image placement could not be checked: {error}", "install the image tools, then run blueprint apply")]
    found = []
    for name in paths:
        try:
            candidates = owners(repo, name, docs)
            blocked = approval_block(repo, name) if len(candidates) == 1 else ""
            multi = len(project_folders(repo)) > 1
        except (OSError, ValueError, subprocess.SubprocessError, BlueprintError) as error:
            found.append((f"{name}: image placement could not be checked: {error}", "repair this image, then run blueprint apply"))
            continue
        if len(candidates) == 1 and Path(name).parent.as_posix() != candidates[0]:
            found.append((f"{name} belongs with service {candidates[0]}", blocked or "run blueprint apply"))
        elif len(candidates) > 1 or (not candidates and multi and Path(name).parent == Path()):
            found.append(
                (
                    f"{name}: no clear owner service ({', '.join(candidates) or 'no application sources'})",
                    "resolve ownership, then run blueprint apply",
                )
            )
    return found
