from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from content_digest import digest_text

from blueprint import code_files, image_registry
from blueprint.compose_pins import COMPOSE
from blueprint.config_at import git_lines
from blueprint.image_references import references
from blueprint.recipes.check_dockerfile_pins import NAME

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.image_references import Pin


@dataclass(frozen=True)
class Update:
    pin: Pin
    before: str
    replacement: str

    @property
    def id(self) -> str:
        value = f"{self.pin.path}\0{self.pin.start}\0{self.pin.end}\0{self.before}\0{self.replacement}"
        return digest_text(value, length=24)


@dataclass(frozen=True)
class Report:
    updates: tuple[Update, ...]
    messages: tuple[str, ...]
    unavailable: bool = False

    @property
    def text(self) -> str:
        return "\n".join(
            (
                "Image pins: same tag only; newer version tags are not checked or applied.",
                *self.messages,
                *(
                    f"{u.pin.path}:{u.pin.line}: behind registry: {u.pin.image} -> {u.replacement}; after the owner's yes: "
                    f'blueprint image-update --approve {u.id} --said "<owner words>"'
                    for u in self.updates
                ),
            )
        )


def tracked(repo: Path, listing: Callable[..., list[str]] = git_lines) -> list[str]:
    outputs = tuple(f"{output}/" for output in code_files.built(repo))
    return [
        p
        for p in listing(repo, "ls-files", "-z")
        if not p.startswith(outputs) and (NAME.search(p) or COMPOSE.search(p)) and not p.endswith(".dockerignore")
    ]


def _safe(repo: Path, rel: str) -> bool:
    path = repo / rel
    return path.resolve().is_relative_to(repo.resolve()) and path.absolute() == path.resolve()


def _tag_problem(pin: Pin) -> str:
    tagged, sep, digest = pin.image.partition("@")
    if "$" in pin.image:
        return pin.reason
    if not sep or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        return pin.reason or "not a digest pin"
    if ":" not in tagged.rsplit("/", 1)[-1]:
        return f"{pin.image}: no version tag to compare"
    return ""


def _registry_digest(tagged: str, resolver: Callable[[str], str], resolved: dict[str, str]) -> str:
    if tagged not in resolved:
        resolved[tagged] = resolver(tagged)
    newer = resolved[tagged]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", newer):
        message = "registry did not return a SHA256 digest"
        raise ValueError(message)
    return newer


def _compare_image_pin(pin: Pin, before: str, resolver: Callable[[str], str], resolved: dict[str, str]) -> Report:
    where = f"{pin.path}:{pin.line}"
    problem = _tag_problem(pin)
    if problem:
        messages = () if problem == "not a digest pin" else (f"{where}: {problem}; left unchanged",)
        return Report((), messages)
    tagged, _, digest = pin.image.partition("@")
    try:
        newer = _registry_digest(tagged, resolver, resolved)
    except (OSError, ValueError) as error:
        return Report((), (f"{where}: {tagged}: registry unreachable or private: {error}; left unchanged",), unavailable=True)
    if newer == digest:
        return Report((), (f"{where}: {pin.image}: current",))
    if pin.reason:
        return Report((), (f"{where}: {pin.image}: behind registry ({newer}); {pin.reason}; left unchanged",))
    literal = before[pin.start : pin.end]
    if digest not in literal:
        return Report((), (f"{where}: behind registry ({newer}); digest is in another declaration; left unchanged",))
    return Report((Update(pin, before, literal.replace(digest, newer)),), ())


def audit(repo: Path, paths: list[str], resolver: Callable[[str], str] | None = None) -> Report:
    repo = repo.resolve()
    resolve = resolver or image_registry.resolve
    updates = []
    messages = []
    resolved: dict[str, str] = {}
    unavailable = False
    for rel in paths:
        if not _safe(repo, rel):
            messages.append(f"{rel}: refusing a symlink or path outside the repository")
            continue
        try:
            before = (repo / rel).read_bytes().decode("utf-8")
        except (OSError, UnicodeError) as error:
            messages.append(f"{rel}: cannot read image declarations: {error}")
            continue
        for pin in references(rel, before, compose=bool(COMPOSE.search(rel))):
            comparison = _compare_image_pin(pin, before, resolve, resolved)
            messages.extend(comparison.messages)
            updates.extend(comparison.updates)
            unavailable |= comparison.unavailable
    return Report(tuple(updates), tuple(messages), unavailable)


def apply(repo: Path, report: Report, approved: list[str], said: str) -> str:
    if not said.strip() or not approved:
        message = "the owner's yes and at least one approved pin ID are required"
        raise ValueError(message)
    by_id = {u.id: u for u in report.updates}
    if set(approved) - by_id.keys():
        message = "approval is stale or unknown; run blueprint --audit and ask the owner again"
        raise ValueError(message)
    edits: dict[str, list[Update]] = {}
    for key in set(approved):
        update = by_id[key]
        edits.setdefault(update.pin.path, []).append(update)
    for rel, selected in edits.items():
        if not _safe(repo, rel) or (repo / rel).read_bytes().decode("utf-8") != selected[0].before:
            message = f"{rel}: file changed since approval; ask the owner again"
            raise ValueError(message)
    messages = []
    for rel, selected in edits.items():
        after = selected[0].before
        for update in sorted(selected, key=lambda u: u.pin.start, reverse=True):
            after = after[: update.pin.start] + update.replacement + after[update.pin.end :]
            messages.append(f"{rel}:{update.pin.line}: updated {update.replacement}")
        (repo / rel).write_bytes(after.encode("utf-8"))
    return "\n".join(messages)


def command(
    args: argparse.Namespace, resolver: Callable[[str], str] = image_registry.resolve, paths: Callable[[Path], list[str]] = tracked
) -> int:
    repo = args.repo.expanduser().resolve()
    try:
        report = audit(repo, paths(repo), resolver)
        if report.unavailable and set(args.approve) - {u.id for u in report.updates}:
            sys.stdout.write(report.text + "\nRegistry comparison incomplete; no approved pins were changed.\n")
            return 1
        output = apply(repo, report, args.approve, args.said)
    except (OSError, ValueError) as error:
        sys.stderr.write(f"image-update: {error}\n")
        return 1
    sys.stdout.write(output + "\n")
    return 0
