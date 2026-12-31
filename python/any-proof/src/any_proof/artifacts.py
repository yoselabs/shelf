from __future__ import annotations

import hashlib
import mimetypes
from typing import TYPE_CHECKING

from any_proof.model import Artifact

if TYPE_CHECKING:
    from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024
LOG_BYTES = 64 * 1024

_EXTRA_MIME = {".webm": "video/webm", ".mp4": "video/mp4", ".txt": "text/plain", ".log": "text/plain", ".json": "application/json"}


def mime_of(path: Path) -> str:
    suffix = path.suffix.lower()
    return _EXTRA_MIME.get(suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def digest_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _label(point: str, role: str, meta: dict[str, str], path: Path) -> str:
    parts = [point, meta.get("role", role), meta.get("case") or path.stem]
    return " ".join(p for p in parts if p)


def read_printed(stdout: str, outdir: Path, evidence_dir: Path, default_role: str, point: str = "") -> tuple[list[Artifact], list[str]]:
    found: list[Artifact] = []
    problems: list[str] = []
    base = outdir.resolve()
    for line in stdout.splitlines():
        if not line.strip():
            continue
        path_text, *pairs = line.split("\t")
        meta = dict(pair.split("=", 1) for pair in pairs if "=" in pair)
        candidate = (base / path_text.strip()).resolve()
        if not candidate.is_relative_to(base):
            problems.append(f"artifact outside the output folder: {path_text}")
        elif not candidate.is_file():
            problems.append(f"artifact not found: {path_text}")
        elif candidate.stat().st_size == 0:
            problems.append(f"artifact is empty: {path_text}")
        elif candidate.stat().st_size > MAX_BYTES:
            problems.append(f"artifact too large: {path_text}")
        else:
            found.append(
                Artifact(
                    path=str(candidate.relative_to(evidence_dir.resolve())),
                    sha256=digest_of(candidate),
                    mime=mime_of(candidate),
                    role=meta.get("role", default_role),
                    case=meta.get("case"),
                    viewport=meta.get("viewport"),
                    label=meta.get("label") or _label(point, default_role, meta, candidate),
                )
            )
    return found, problems


def write_text_artifact(path: Path, text: str, evidence_dir: Path, role: str) -> Artifact:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return Artifact(
        str(path.resolve().relative_to(evidence_dir.resolve())), digest_of(path), "text/plain", role, label=path.name, text=text
    )


def verify(artifact: Artifact, evidence_dir: Path) -> str | None:
    target = (evidence_dir / artifact.path).resolve()
    if not target.is_relative_to(evidence_dir.resolve()) or not target.is_file():
        return f"artifact missing: {artifact.path}"
    if digest_of(target) != artifact.sha256:
        return f"artifact changed since it was made: {artifact.path}"
    return None
