from __future__ import annotations

import posixpath
import re
from dataclasses import replace
from fnmatch import fnmatch
from pathlib import Path

from blueprint import agents_block, escape_ledger, findings, image_placement, receipt, stack_seam


def _move_reference_generated_or_history(name: str, text: str) -> bool:
    path = Path(name)
    return (
        text.startswith(("# rendered", "<!-- rendered"))
        or name.startswith((".config/blueprint/", ".blueprint/"))
        or path.name.upper().startswith("CHANGELOG")
        or "changes" in path.parts
    )


def _move_reference_record(name: str) -> bool:
    records = {findings.RECORD, *(ledger.record for ledger, _ in escape_ledger.LEDGERS)}
    return name in records or (name.startswith(".config/") and ("receipt" in name or "record" in name))


def _move_reference_keep_managed(before: str, after: str) -> str:
    managed = False
    kept = []
    for old, new in zip(before.splitlines(keepends=True), after.splitlines(keepends=True), strict=True):
        managed = managed or agents_block.BEGIN in old
        kept.append(old if managed else new)
        managed = managed and agents_block.END not in old
    return "".join(kept)


def _move_reference_operational(name: str) -> bool:
    path = Path(name)
    manifests = {s.container_manifest for s in stack_seam.LAYOUTS.values() if s.container_manifest}
    return path.name in {"justfile", *manifests} or path.suffix in {".sh", ".just", ".yml", ".yaml"}


def _move_reference_indirect(text: str, old: str) -> str:
    folder, _, base = old.rpartition("/")
    if not folder:
        return ""
    parent, leaf = re.escape(folder), re.escape(base)
    for glob in re.finditer(rf"(?<![\w./-]){parent}/[\w.*?/\[\]-]+", text):
        raw = glob[0].rstrip(".")
        if any(c in raw for c in "*?[") and fnmatch(old, raw):
            return f"{text.count(chr(10), 0, glob.start()) + 1}: cannot rewrite Dockerfile glob for {old}"
    patterns = {
        "joined path": rf"['\"]{parent}/?['\"]\)?\s*(?:/|\+|,)\s*['\"]/?{leaf}['\"]",
        "build working directory": rf"(?<![\w-])(?:cd\s+|working-directory:\s*)['\"]?{parent}/?['\"]?\s*(?:\n|[;&])",
        "directory build context": rf"docker\s+(?:build|buildx\s+build)\b[^\n#;&]*\s(?:\./)?{parent}/?(?=\s*(?:\n|$|[#;&]))",
    }
    for reason, pattern in patterns.items():
        if match := re.search(pattern, text):
            if reason == "build working directory" and not re.search(r"docker\s+(?:build|buildx\s+build)\b", text[match.end() :]):
                continue
            return f"{text.count(chr(10), 0, match.start()) + 1}: cannot rewrite {reason} for {old}"
    return ""


def _move_reference_text(name: str, text: str, moves: dict[str, str]) -> str:
    folder = Path(name).parent.as_posix()
    destination = Path(moves.get(name, name)).parent.as_posix()

    def token(match: re.Match[str]) -> str:
        raw = match[0].rstrip(".")
        punctuation = match[0][len(raw) :]
        local = posixpath.normpath(posixpath.join(folder, raw))
        if raw.startswith(("../", "./")) and local in moves:
            return posixpath.relpath(moves[local], destination) + punctuation
        if "/" in raw and raw in moves:
            return moves[raw] + punctuation
        if local in moves and (_move_reference_operational(name) or raw.startswith(("Dockerfile", "Containerfile"))):
            return posixpath.relpath(moves[local], destination) + punctuation
        if raw in moves and name.startswith(".github/workflows/"):
            return moves[raw] + punctuation
        return match[0]

    return re.sub(r"(?<![\w./-])[\w.*?-]+(?:/[\w.*?-]+)*(?![\w./-])", token, text)


def _move_reference_receipts(repo: Path, moves: dict[str, str], edits: dict[str, str]) -> None:
    entries = receipt.load(repo)
    if not any(name in entries for name in moves):
        return
    if any(target in entries for target in moves.values()):
        message = f"{receipt.FILE}:1: destination receipt key already exists"
        raise ValueError(message)
    updated = []
    for name, entry in entries.items():
        digest = entry.sha256
        if name in moves and name in edits and receipt.digest(repo, name) == digest:
            digest = receipt.content_digest(edits[name].encode("utf-8", errors="surrogateescape"))
        updated.append(replace(entry, path=moves.get(name, name), sha256=digest))
    edits[receipt.FILE] = receipt.text(updated)


def prepare(repo: Path, moves: dict[str, str], planned: dict[str, str]) -> dict[str, str]:
    edits = dict(planned)
    for name in image_placement.tracked_files(repo):
        path = repo / name
        if name == receipt.FILE or not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
            continue
        before = path.read_text(encoding="utf-8", errors="surrogateescape")
        if _move_reference_generated_or_history(name, before):
            continue
        for old in moves:
            if failure := _move_reference_indirect(before, old):
                message = f"{name}:{failure}; kept all image files"
                raise ValueError(message)
        after = _move_reference_keep_managed(before, _move_reference_text(name, planned.get(name, before), moves))
        if after != before and _move_reference_record(name):
            line = next(n for n, (old, new) in enumerate(zip(before.splitlines(), after.splitlines(), strict=True), 1) if old != new)
            message = f"{name}:{line}: a saved record names an old path and apply cannot rewrite it; kept all image files"
            raise ValueError(message)
        if after != before:
            edits[name] = after
    _move_reference_receipts(repo, moves, edits)
    return edits
