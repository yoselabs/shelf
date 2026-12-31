from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json

from any_proof.errors import EvidenceError
from any_proof.model import Evidence, is_object

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class Found:
    directory: Path
    evidence: Evidence


def evidence_dir(root: Path, feature: str, tip: str) -> Path:
    return root / feature / tip


def save(directory: Path, evidence: Evidence) -> None:
    atomic_write_json(directory / "evidence.json", evidence.to_json(), indent=2)


def load(directory: Path) -> Evidence | None:
    path = directory / "evidence.json"
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        msg = f"{path} is not readable evidence: {error}"
        raise EvidenceError(msg) from error
    if not is_object(raw):
        msg = f"{path} is not readable evidence: not an object"
        raise EvidenceError(msg)
    try:
        return Evidence.from_json(raw)
    except (ValueError, KeyError) as error:
        msg = f"{path} is not readable evidence: {error}"
        raise EvidenceError(msg) from error


def latest(root: Path, feature: str) -> Found | None:
    found = []
    for candidate in sorted((root / feature).glob("*/evidence.json")):
        evidence = load(candidate.parent)
        if evidence is not None:
            found.append((evidence.made_at, candidate.parent, evidence))
    if not found:
        return None
    _, directory, evidence = max(found, key=lambda entry: (entry[0], str(entry[1])))
    return Found(directory, evidence)


def copy_artifact_files(source: Path, target: Path, paths: list[str]) -> None:
    for relative in paths:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / relative, destination)
