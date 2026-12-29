from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Vendor", "dir_files", "newer_tags", "tag_files", "tree_hash"]

_GIT_TIMEOUT_S = 120
_VERSION = re.compile(r"-v(\d+(?:\.\d+)*)$")


_MANIFEST_DEPTH = 2


def tree_hash(files: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for rel in sorted(files):
        data = files[rel]
        h.update(rel.encode("utf-8") + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()


def dir_files(path: Path) -> dict[str, bytes]:
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(path.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }


def _git(shelf: Path, *args: str) -> bytes:
    shelf = next((p for p in (shelf.resolve(), *shelf.resolve().parents) if (p / ".git").exists()), shelf)
    return subprocess.run(["git", "-C", str(shelf), *args], check=True, capture_output=True, timeout=_GIT_TIMEOUT_S).stdout


def tag_files(shelf: Path, name: str, tag: str) -> dict[str, bytes]:
    prefix = f"{_member(shelf, name.replace('_', '-'), tag)}/src/{name}"
    raw = _git(shelf, "archive", tag, prefix)
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        for m in tar.getmembers():
            member = tar.extractfile(m) if m.isfile() else None
            if member is not None and m.name.startswith(prefix + "/"):
                out[m.name[len(prefix) + 1 :]] = member.read()
    if not out:
        msg = f"no files at {tag}:{prefix}"
        raise ValueError(msg)
    return out


def _member(shelf: Path, name: str, tag: str) -> str:
    paths = _git(shelf, "ls-tree", "-r", "--name-only", tag).decode().splitlines()
    for manifest in (Path(p) for p in paths if Path(p).name == "pyproject.toml" and len(Path(p).parts) <= _MANIFEST_DEPTH):
        data = tomllib.loads(_git(shelf, "show", f"{tag}:{manifest.as_posix()}").decode())
        workspace = data.get("tool", {}).get("uv", {}).get("workspace")
        if workspace is None:
            continue
        for path in (Path(p).parent for p in paths if Path(p).name == "pyproject.toml"):
            if path.name == name and path != manifest.parent and path.is_relative_to(manifest.parent):
                rel = path.relative_to(manifest.parent)
                if any(rel.match(p) for p in workspace["members"]) and not any(rel.match(p) for p in workspace.get("exclude", [])):
                    return path.as_posix()
    message = f"no workspace member {name!r} at {tag}"
    raise ValueError(message)


def _version_key(tag: str, stem: str) -> tuple[int, ...] | None:
    m = _VERSION.search(tag)
    return tuple(int(x) for x in m.group(1).split(".")) if m and tag == stem + m.group(0) else None


def newer_tags(shelf: Path, name: str, tag: str) -> list[str]:
    stem = name.replace("_", "-")
    found = sorted(
        (key, t) for t in _git(shelf, "tag", "--list", f"{stem}-v*").decode().split() if (key := _version_key(t, stem)) is not None
    )
    have = _version_key(tag, stem)
    out: list[str] = []
    for key, t in found:
        if have is not None:
            if key > have:
                out.append(t)
        elif subprocess.run(
            ["git", "-C", str(shelf), "merge-base", "--is-ancestor", t, tag], check=False, timeout=_GIT_TIMEOUT_S
        ).returncode:
            out.append(t)
    return out


def _install(dest: Path, files: dict[str, bytes]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{dest.name}.new-", dir=dest.parent))
    parked = stage.with_name(stage.name.replace(".new-", ".old-", 1))
    try:
        for rel, data in files.items():
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            _ = target.write_bytes(data)
        if dest.is_dir():
            dest.rename(parked)
        stage.rename(dest)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        if parked.is_dir() and not dest.exists():
            parked.rename(dest)
        raise
    shutil.rmtree(parked, ignore_errors=True)


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        _ = tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class Vendor:
    vendor_dir: Path
    manifest_path: Path

    def load(self) -> list[dict[str, str]]:
        if not self.manifest_path.is_file():
            return []
        entries: list[dict[str, str]] = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return entries

    def sync(self, name: str, tag: str | None = None, *, shelf: Path) -> dict[str, str]:
        name = name.replace("-", "_")
        entries = self.load()
        old = next((e for e in entries if e["name"] == name), None)
        tag = tag or (old or {}).get("shelf_tag")
        if not tag:
            msg = f"no recorded tag for {name}; pass one"
            raise ValueError(msg)
        commit = _git(shelf, "rev-parse", tag + "^{commit}").decode().strip()
        files = tag_files(shelf, name, tag)
        _install(self.vendor_dir / name, files)
        entry = {"name": name, "shelf_tag": tag, "shelf_commit": commit, "tree_hash": tree_hash(files)}
        kept = [e for e in entries if e["name"] != name]
        text = json.dumps(sorted([*kept, entry], key=lambda e: e["name"]), indent=2) + "\n"
        _write_text_atomic(self.manifest_path, text)
        return entry

    def check(self, shelf: Path | None = None) -> tuple[list[str], list[str]]:
        drift: list[str] = []
        warnings: list[str] = []
        for e in self.load():
            path = self.vendor_dir / e["name"]
            if not path.is_dir():
                drift.append(f"{e['name']}: {path} is missing")
                continue
            got = tree_hash(dir_files(path))
            if got != e["tree_hash"]:
                drift.append(f"{e['name']}: vendored tree hash {got[:12]} != recorded {e['tree_hash'][:12]}")
            if shelf is not None:
                want = tree_hash(tag_files(shelf, e["name"], e["shelf_tag"]))
                if want != e["tree_hash"]:
                    drift.append(f"{e['name']}: tag {e['shelf_tag']} content hash {want[:12]} != recorded {e['tree_hash'][:12]}")
                newer = newer_tags(shelf, e["name"], e["shelf_tag"])
                if newer:
                    warnings.append(f"{e['name']}: newer shelf tag {newer[-1]} exists (recorded {e['shelf_tag']})")
        return drift, warnings
