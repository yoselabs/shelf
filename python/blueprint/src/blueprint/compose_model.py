from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path

import stream_proc

from blueprint import projects
from blueprint.compose_pins import tracked
from blueprint.config_at import as_table
from blueprint.dockerfile_stages import stages
from blueprint.errors import BlueprintError
from blueprint.model_walk import as_list

Document = dict[str, object]


@dataclass(frozen=True)
class Bundle:
    paths: tuple[str, ...]
    contents: Document

    @property
    def label(self) -> str:
        return " + ".join(self.paths)


def table(value: object) -> Document:
    return as_table(value)


def parse(repo: Path, files: list[str], conftest: str = "conftest") -> dict[str, Document]:
    if not files:
        return {}
    done = stream_proc.completed([conftest, "parse", "--combine", *files], cwd=repo, capture_output=True, text=True, check=True, timeout=30)
    return {str(row["path"]): table(row["contents"]) for row in json.loads(done.stdout)}


def files() -> list[str]:
    return [p.as_posix() for p in tracked()]


def merge(base: Document, overlay: Document, key: str = "") -> Document:
    result = copy.deepcopy(base)
    for name, value in overlay.items():
        previous = result.get(name)
        if isinstance(value, dict) and isinstance(previous, dict):
            result[name] = merge(table(previous), table(value), name)
        elif isinstance(value, list) and isinstance(previous, list) and name not in {"command", "entrypoint"} and key != "healthcheck":
            result[name] = as_list(previous) + [v for v in as_list(value) if v not in as_list(previous)]
        else:
            result[name] = copy.deepcopy(value)
    return result


def _compose_addition(path: str, doc: Document) -> bool:
    return any(not (table(s).get("image") or table(s).get("build")) for s in table(doc.get("services")).values()) or Path(
        path
    ).stem.endswith((".override", ".local", ".port"))


def _addition_matches(path: str, doc: Document, addition: str, fragment: Document) -> bool:
    services = table(fragment.get("services"))
    required = {name for name, service in services.items() if not (table(service).get("image") or table(service).get("build"))}
    if not required:
        required = set(services)
    return (
        Path(path).parent == Path(addition).parent
        and Path(path).stem.split(".")[0] == Path(addition).stem.split(".")[0]
        and required <= set(table(doc.get("services")))
        and (not fragment.get("name") or not doc.get("name") or fragment["name"] == doc["name"])
    )


def bundles(documents: dict[str, Document]) -> list[Bundle]:
    result = []
    fragments = {p: d for p, d in documents.items() if _compose_addition(p, d)}
    for path, doc in documents.items():
        if path in fragments:
            continue
        additions = [(p, d) for p, d in fragments.items() if _addition_matches(path, doc, p, d)]
        if additions:
            result.extend(Bundle((path, p), merge(doc, addition)) for p, addition in additions)
        else:
            result.append(Bundle((path,), copy.deepcopy(doc)))
    for path in fragments:
        if not any(path in bundle.paths for bundle in result):
            message = f"{path}: Compose additions have no main file in their folder; add compose.yml with image/build services"
            raise BlueprintError(message)
    return result


def build(repo: Path, compose: str, service: Document) -> tuple[Path, str] | None:
    spec = service.get("build")
    if not spec:
        return None
    options = table(spec)
    context = options.get("context", ".") if options else spec
    if "://" in str(context) or str(context).startswith("git@"):
        return None
    path = (repo / compose).parent / str(context) / str(options.get("dockerfile", "Dockerfile"))
    return path.resolve(), str(options.get("target", ""))


def targets(repo: Path, documents: dict[str, Document]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for bundle in bundles(documents):
        for value in table(bundle.contents.get("services")).values():
            if selected := build(repo, bundle.paths[0], table(value)):
                dockerfile, target = selected
                if target and dockerfile.is_relative_to(repo.resolve()):
                    result.setdefault(dockerfile.relative_to(repo.resolve()).as_posix(), set()).add(target)
    return result


def own_dockerfile(repo: Path, path: str, name: str, service: Document, documents: dict[str, Document]) -> tuple[Path, str] | None:
    if selected := build(repo, path, service):
        return selected
    if "${IMAGE_TAG" not in str(service.get("image", "")):
        return None
    known = {
        selected
        for p, doc in documents.items()
        for n, s in table(doc.get("services")).items()
        if n == name and Path(p).parent == Path(path).parent and (selected := build(repo, p, table(s)))
    }
    if len(known) == 1:
        return next(iter(known))
    folder = (repo / path).parent
    for candidate in (folder / f"Dockerfile.{name}", folder / f"{name}.Dockerfile", folder / name / "Dockerfile", folder / "Dockerfile"):
        if candidate.is_file():
            target = next((s.name for s in stages(candidate) if s.name.lower() == name.lower()), "")
            return candidate.resolve(), target
    return _beside_its_service(repo, name) if Path(path).parent == Path("deploy") else None


def _beside_its_service(repo: Path, name: str) -> tuple[Path, str] | None:
    beside = [repo / p.folder / "Dockerfile" for p in projects.discover(repo)]
    found = [f for f in beside if f.is_file()]
    chosen = [f for f in found if f.parent.name == name] or found
    if len(chosen) != 1:
        return None
    target = next((s.name for s in stages(chosen[0]) if s.name.lower() == name.lower()), "")
    return chosen[0].resolve(), target


def one_shots(doc: Document) -> set[str]:
    return {
        name
        for service in table(doc.get("services")).values()
        for name, dependency in table(table(service).get("depends_on")).items()
        if table(dependency).get("condition") == "service_completed_successfully"
    }
