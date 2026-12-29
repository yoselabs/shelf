from __future__ import annotations

from dataclasses import dataclass, field

LS_FILES = ("ls-files", "-s", "-t", "-z", "--cached", "--others", "--exclude-standard")
_UNTRACKED = "?"


@dataclass(frozen=True)
class FileListing:
    tracked: tuple[str, ...]
    untracked: tuple[str, ...]
    modes: dict[str, str]
    blobs: dict[str, str] = field(default_factory=dict)

    @property
    def visible(self) -> tuple[str, ...]:
        return self.tracked + self.untracked


def parse(output: str) -> FileListing:
    tracked: list[str] = []
    untracked: list[str] = []
    modes: dict[str, str] = {}
    blobs: dict[str, str] = {}
    for entry in filter(None, output.split("\0")):
        tag, _, rest = entry.partition(" ")
        if tag == _UNTRACKED:
            untracked.append(rest)
            continue
        fields, _, path = rest.partition("\t")
        if path not in modes:
            tracked.append(path)
            modes[path], blobs[path] = fields.split(" ")[:2]
    return FileListing(tuple(tracked), tuple(untracked), modes, blobs)


def under(paths: tuple[str, ...], folder: str) -> list[str]:
    return [p for p in paths if p == folder or p.startswith(f"{folder}/")]
