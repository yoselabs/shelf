from __future__ import annotations

import posixpath
import re
import tempfile
from pathlib import Path

from blueprint import compose_model


def reference(old: str) -> re.Pattern[str]:
    return re.compile(r"(?<![\w./-])(?:\./)?" + re.escape(old) + r"(?![\w./-])")


def _image_compose_service(repo: Path, name: str, move: tuple[str, str], service: compose_model.Document) -> tuple[str, str] | None:
    old, new = move
    selected = compose_model.build(repo, name, service)
    if not selected or selected[0] != (repo / old).resolve():
        return None
    options = compose_model.table(service.get("build"))
    raw = options.get("dockerfile")
    if raw is None:
        message = f"{name}: implicit Dockerfile cannot be rewritten safely"
        raise ValueError(message)
    context = ((repo / name).parent / str(options.get("context", "."))).resolve()
    return str(raw), posixpath.relpath(repo / new, context)


def _image_compose_references(repo: Path, move: tuple[str, str], docs: dict[str, compose_model.Document], edits: dict[str, str]) -> bool:
    affected = False
    for name, doc in docs.items():
        for value in compose_model.table(doc.get("services")).values():
            selected = _image_compose_service(repo, name, move, compose_model.table(value))
            if selected is None:
                continue
            before = edits.get(name, (repo / name).read_text(encoding="utf-8"))
            edits[name] = reference(selected[0]).sub(selected[1], before)
            affected = True
    return affected


def _image_compose_validate(
    repo: Path, move: tuple[str, str], docs: dict[str, compose_model.Document], after: dict[str, compose_model.Document]
) -> None:
    old, new = move
    for name, doc in docs.items():
        services = compose_model.table(after.get(name, {}).get("services"))
        for key, value in compose_model.table(doc.get("services")).items():
            before = compose_model.build(repo, name, compose_model.table(value))
            expected = ((repo / new).resolve(), before[1]) if before and before[0] == (repo / old).resolve() else before
            if compose_model.build(repo, name, compose_model.table(services.get(key))) != expected:
                message = f"{name}: rewritten Compose build does not resolve to {new}; kept {old}"
                raise ValueError(message)
            before_options = compose_model.table(compose_model.table(value).get("build"))
            after_options = compose_model.table(compose_model.table(services.get(key)).get("build"))
            if before_options.get("context", ".") != after_options.get("context", "."):
                message = f"{name}: rewriting would change the build context; kept {old}"
                raise ValueError(message)


def rewrite(
    repo: Path, move: tuple[str, str], docs: dict[str, compose_model.Document], edits: dict[str, str]
) -> dict[str, compose_model.Document]:
    if not _image_compose_references(repo, move, docs, edits):
        return docs
    with tempfile.TemporaryDirectory(prefix="blueprint-image-move-") as temporary:
        staged = Path(temporary)
        for name in docs:
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(edits.get(name, (repo / name).read_text(encoding="utf-8")), encoding="utf-8")
        after = compose_model.parse(staged, list(docs))
    _image_compose_validate(repo, move, docs, after)
    return after
