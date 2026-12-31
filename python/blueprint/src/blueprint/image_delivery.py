from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import config, config_at, exception_records, owner_yes, rendered_header

if TYPE_CHECKING:
    from blueprint.image_entry import ImageEntry

WORKFLOW = ".github/workflows/image.yml"
LOCAL = ".config/blueprint/image.just"
SCAN_RULE = "image.vulnerability"
_TEMPLATES = Path(__file__).with_name("image_templates")
_HEADER = "# rendered image delivery sha256="
_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


def _delivery_path(repo: Path, name: str) -> Path:
    target = repo / name
    if not _PATH.fullmatch(name) or ".." in Path(name).parts or not target.resolve().is_relative_to(repo.resolve()):
        message = f"image path must stay inside the repository: {name!r}"
        raise ValueError(message)
    return target


def validate(repo: Path, entry: ImageEntry) -> None:
    if not re.fullmatch(r"ghcr\.io/[a-z0-9][a-z0-9_.-]*(?:/[a-z0-9][a-z0-9_.-]*)+", entry.image):
        message = "--image must be an untagged, lowercase ghcr.io/owner/name"
        raise ValueError(message)
    if not entry.said.strip() or entry.decided_by != "owner" or entry.confirmed_on is None:
        message = "image delivery needs the owner's yes, recorded by blueprint image yes --said"
        raise ValueError(message)
    if entry.homelab_stack and (not re.fullmatch(r"[a-z0-9][a-z0-9-]*", entry.homelab_stack) or not entry.homelab_said.strip()):
        message = "--homelab-stack needs a lowercase stack name and --homelab-said quoting the owner's yes"
        raise ValueError(message)
    for name in (entry.dockerfile, entry.compose, (Path(entry.dockerfile).parent / "smoke.sh").as_posix()):
        if not _delivery_path(repo, name).is_file():
            message = f"image delivery needs file {name}"
            raise ValueError(message)
    if not _delivery_path(repo, entry.context).is_dir():
        message = f"image delivery needs directory {entry.context}"
        raise ValueError(message)


def _scan_exceptions(repo: Path) -> str:
    docs = exception_records.documents(repo)
    entries = []
    for record in exception_records.records(docs):
        data = record.data
        if record.kind != "override" or data.get("id") != SCAN_RULE:
            continue
        expires, confirmed = data.get("expires"), data.get("confirmed_on")
        scope, said, reason = data.get("scope"), data.get("said"), data.get("reason")
        if not isinstance(expires, date) or not isinstance(confirmed, date):
            continue
        if not isinstance(scope, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]+", scope):
            continue
        if not isinstance(said, str) or not said.strip() or not isinstance(reason, str) or not reason.strip():
            continue
        if data.get("decided_by") != "owner":
            continue
        if record.approved_claim != owner_yes.confirmation_token(docs.values(), data, record.where):
            continue
        entries.append({"vulnerability": scope, "reason": reason, "expires": str(expires), "confirmed_on": str(confirmed)})
    return repr(entries)


def files(repo: Path) -> dict[str, str]:
    state, _, source = config.state(repo)
    entry = state.image
    if not entry.image:
        return {}
    try:
        validate(repo, entry)
    except ValueError as exc:
        raise ModuleNotFoundError(str(exc), path=WORKFLOW) from exc
    docs = exception_records.documents(repo)
    data = config_at.as_table(config_at.read_toml(repo / str(source)).get("image"))
    if not entry.approved_claim or entry.approved_claim != owner_yes.confirmation_token(docs.values(), data, "image"):
        message = "image delivery changed since the owner's yes; record it with blueprint image yes"
        raise ModuleNotFoundError(message, path=WORKFLOW)
    body = (_TEMPLATES / "image.yml.tmpl").read_text()
    for key, value in {
        "IMAGE": entry.image,
        "CONTEXT": entry.context,
        "DOCKERFILE": entry.dockerfile,
        "SMOKE": (Path(entry.dockerfile).parent / "smoke.sh").as_posix(),
        "COMPOSE": entry.compose,
        "EXCEPTIONS": _scan_exceptions(repo),
    }.items():
        body = body.replace(f"@{key}@", value)
    if entry.homelab_stack:
        body += (_TEMPLATES / "image-deploy.yml.tmpl").read_text().replace("@STACK@", entry.homelab_stack)
    workflow = f"{_HEADER}{rendered_header.body_digest(body)}: never edit\n{body}"
    local = (
        "image-test:\n"
        f"    docker build --platform linux/amd64 -t blueprint-image-test -f {entry.dockerfile} {entry.context}\n"
        f"    sh {(Path(entry.dockerfile).parent / 'smoke.sh').as_posix()} blueprint-image-test\n"
    )
    return {WORKFLOW: workflow, LOCAL: local}


def require_writable(repo: Path) -> None:
    if not config.state(repo)[0].image.image:
        return
    path = repo / WORKFLOW
    if not path.exists():
        return
    current = path.read_text()
    header, _, body = current.partition("\n")
    if header != f"{_HEADER}{rendered_header.body_digest(body)}: never edit":
        message = f"hand-written or edited {WORKFLOW}: kept; reconcile it and remove it before opting in or rendering"
        raise ModuleNotFoundError(message, path=WORKFLOW)


def accepted(repo: Path, name: str) -> bool:
    if name != WORKFLOW:
        return False
    try:
        expected = files(repo).get(WORKFLOW)
        return expected is not None and (repo / name).read_text() == expected
    except (OSError, ValueError, ModuleNotFoundError):
        return False
