from __future__ import annotations

import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from blueprint import compose_model, image_move_compose, image_move_references, image_placement
from blueprint.errors import BlueprintError


@dataclass
class _ImageMove:
    old: str
    new: str
    context: str
    moves: list[tuple[str, str]] = field(default_factory=list)
    edits: dict[str, str] = field(default_factory=dict)
    copies: set[str] = field(default_factory=set)


def _image_target(repo: Path, owner: str, old: str, siblings: list[str]) -> str:
    name = Path(old).name
    suffix = name.removeprefix("Dockerfile") if name.startswith("Dockerfile.") else ""
    if name.endswith(".Dockerfile"):
        suffix = "." + name.removesuffix(".Dockerfile")
    plain = Path(owner) / "Dockerfile"
    needed = len(siblings) > 1 or (repo / plain).exists()
    return (Path(owner) / ("Dockerfile" + (suffix if needed else ""))).as_posix()


def _image_safe_paths(repo: Path, names: list[str]) -> None:
    for name in names:
        path = repo / name
        if path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
            message = f"{name}: refusing a move through a symlink or outside the repository"
            raise ValueError(message)


def _image_apply_moves(repo: Path, move: _ImageMove, originals: dict[str, tuple[bytes, int]], created: list[str]) -> None:
    for source, target in move.moves:
        path = repo / target
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            created.append(target)
            stream.write(originals[source][0])
        path.chmod(originals[source][1])
    for name, text in move.edits.items():
        (repo / dict(move.moves).get(name, name)).write_text(text, encoding="utf-8", errors="surrogateescape")
        if name in move.copies:
            (repo / name).write_text(text, encoding="utf-8", errors="surrogateescape")
    for source, _ in move.moves:
        if source not in move.copies:
            (repo / source).unlink()


def _image_write_moves(repo: Path, move: _ImageMove) -> None:
    moves = move.moves
    edits = move.edits
    originals = {name: ((repo / name).read_bytes(), (repo / name).stat().st_mode) for name in {s for s, _ in moves} | edits.keys()}
    created: list[str] = []
    try:
        _image_apply_moves(repo, move, originals, created)
    except OSError:
        for name, (data, mode) in originals.items():
            (repo / name).write_bytes(data)
            (repo / name).chmod(mode)
        for name in created:
            (repo / name).unlink()
        raise


def _image_prune(repo: Path, old: str) -> str:
    folder = (repo / old).parent
    while folder != repo:
        if any(sorted(folder.iterdir())):
            return ""
        try:
            folder.rmdir()
        except OSError as error:
            return f"kept empty directory {folder.relative_to(repo)}: {error}"
        folder = folder.parent
    return ""


def _image_smoke(repo: Path, move: _ImageMove, paths: list[str]) -> None:
    old_smoke = (Path(move.old).parent / "smoke.sh").as_posix()
    new_smoke = (Path(move.new).parent / "smoke.sh").as_posix()
    siblings = [
        p
        for p in paths
        if (repo / p).is_file()
        and (
            Path(p).parent == Path(move.old).parent
            or (old_smoke == "deploy/smoke.sh" and not (repo / Path(p).parent / "smoke.sh").is_file())
        )
    ]
    if old_smoke == new_smoke or len(siblings) != 1 or not (repo / old_smoke).is_file():
        return
    move.moves.append((old_smoke, new_smoke))


def _image_ignore(repo: Path, move: _ImageMove, docs: dict[str, compose_model.Document], paths: list[str]) -> None:
    old_ignore, new_ignore = move.old + ".dockerignore", move.new + ".dockerignore"
    if (repo / old_ignore).is_file():
        move.moves.append((old_ignore, new_ignore))
    elif move.context == "." and (repo / ".dockerignore").is_file() and not (repo / new_ignore).exists():
        shared = any(
            p != move.old
            and (repo / p).is_file()
            and image_placement.context(repo, p, docs) == "."
            and not (repo / (p + ".dockerignore")).is_file()
            for p in paths
        )
        move.moves.append((".dockerignore", new_ignore))
        if shared:
            move.copies.add(".dockerignore")


def _image_prepare(repo: Path, move: _ImageMove, docs: dict[str, compose_model.Document], paths: list[str]) -> None:
    move.moves.append((move.old, move.new))
    _image_ignore(repo, move, docs, paths)
    _image_smoke(repo, move, paths)
    after = image_move_compose.rewrite(repo, (move.old, move.new), docs, move.edits)
    moved = {source: target for source, target in move.moves if source not in move.copies}
    move.edits = image_move_references.prepare(repo, moved, move.edits)
    if image_placement.context(repo, move.new, after, repo / move.old) != move.context:
        message = f"{move.old}: cannot preserve build context {move.context!r} at {move.new}; kept"
        raise ValueError(message)
    _image_safe_paths(repo, [*(p for pair in move.moves for p in pair), *move.edits])
    for _, target in move.moves:
        if (repo / target).exists():
            message = f"{target}: target exists; kept {move.old}"
            raise ValueError(message)


def _image_move_one(repo: Path, old: str, new: str, docs: dict[str, compose_model.Document], paths: list[str]) -> str:
    move = _ImageMove(old, new, image_placement.context(repo, old, docs))
    _image_prepare(repo, move, docs, paths)
    _image_write_moves(repo, move)
    messages = [f"moved {old} to {new}; build context remains {move.context}"]
    if directory := _image_prune(repo, old):
        messages.append(directory)
    return "\n".join(messages)


def _image_requests(repo: Path, paths: list[str], docs: dict[str, compose_model.Document]) -> tuple[dict[str, str], list[str]]:
    owned: dict[str, str] = {}
    messages = []
    for old in image_placement.placement_candidates(paths):
        candidates = image_placement.owners(repo, old, docs)
        if len(candidates) == 1:
            owned[old] = candidates[0]
        elif len(candidates) > 1:
            messages.append(f"{old}: no clear owner service ({', '.join(candidates)}); kept")
    wanted = {
        old: _image_target(repo, owner, old, [p for p, folder in owned.items() if folder == owner])
        for old, owner in owned.items()
        if Path(old).parent.as_posix() != owner
    }
    return wanted, messages


def _image_perform(repo: Path, wanted: dict[str, str], docs: dict[str, compose_model.Document], paths: list[str]) -> list[str]:
    counts = Counter(wanted.values())
    messages = []
    for old, new in wanted.items():
        if block := image_placement.approval_block(repo, old):
            messages.append(block)
            continue
        if counts[new] > 1 or (repo / new).exists():
            messages.append(f"{old}: target {new} is occupied or claimed by several images; kept")
            continue
        try:
            messages.append(_image_move_one(repo, old, new, docs, paths))
            docs = image_placement.documents(repo)
            paths = image_placement.dockerfiles(repo)
        except (OSError, ValueError, subprocess.SubprocessError, BlueprintError) as error:
            said = str(getattr(error, "stderr", "") or "").strip()
            messages.append(f"{old}: not moved: {error}{': ' + said if said else ''}")
    return messages


def apply(repo: Path) -> str:
    paths = image_placement.dockerfiles(repo)
    if not image_placement.placement_candidates(paths):
        return ""
    try:
        docs = image_placement.documents(repo)
        wanted, messages = _image_requests(repo, paths, docs)
        messages += _image_perform(repo, wanted, docs, paths)
    except (OSError, ValueError, subprocess.SubprocessError, BlueprintError) as error:
        return f"Image placement could not be checked: {error}; files kept"
    return "\n".join(messages)
