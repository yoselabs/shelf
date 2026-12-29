from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch


@dataclass(frozen=True)
class Workspace:
    include: tuple[str, ...]
    exclude: tuple[str, ...]

    def lists(self, folder: str) -> bool:
        return any(fnmatch(folder, pattern.removeprefix("./").rstrip("/")) for pattern in self.include) and not any(
            fnmatch(folder, pattern.removeprefix("./").rstrip("/")) for pattern in self.exclude
        )


@dataclass(frozen=True)
class Manifest:
    folder: str
    language: str
    workspace: Workspace | None

    def relative(self, folder: str) -> str | None:
        if folder == self.folder:
            return None
        if self.folder == ".":
            return folder
        return folder.removeprefix(f"{self.folder}/") if folder.startswith(f"{self.folder}/") else None


@dataclass(frozen=True)
class Root:
    folder: str
    language: str
    members: tuple[str, ...]
    workspace: bool
    unlisted_in: str


def grouped(manifests: tuple[Manifest, ...]) -> tuple[Root, ...]:
    owners: dict[Manifest, Manifest] = {}
    enclosing: dict[Manifest, str] = {}
    for manifest in manifests:
        workspaces = sorted(
            (
                parent
                for parent in manifests
                if parent.language == manifest.language and parent.workspace is not None and parent.relative(manifest.folder) is not None
            ),
            key=lambda parent: len(parent.folder),
            reverse=True,
        )
        if workspaces:
            enclosing[manifest] = workspaces[0].folder
        for parent in workspaces:
            relative = parent.relative(manifest.folder)
            if parent.workspace is not None and relative is not None and parent.workspace.lists(relative):
                owners[manifest] = parent
                break
    members: dict[Manifest, list[str]] = {}
    for manifest, parent in sorted(owners.items(), key=lambda item: len(item[0].folder)):
        owner = owners.get(parent, parent)
        owners[manifest] = owner
        members.setdefault(owner, []).append(manifest.folder)
    return tuple(
        Root(
            manifest.folder,
            manifest.language,
            tuple(sorted(members.get(manifest, []))),
            manifest.workspace is not None,
            enclosing.get(manifest, ""),
        )
        for manifest in sorted(manifests, key=lambda manifest: manifest.folder)
        if manifest not in owners
    )
