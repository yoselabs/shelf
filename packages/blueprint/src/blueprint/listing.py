"""The repo's file listing, parsed from one `git ls-files` so a whole audit asks git once.

`git ls-files -s -t -z --cached --others --exclude-standard` prints a tracked file as `<tag> <mode> <sha> <stage>\\t<path>` and an
untracked one git does not ignore as `? <path>`: tracked, untracked and the file mode of every tracked path in one process start.
"""

from __future__ import annotations

from dataclasses import dataclass, field

LS_FILES = ("ls-files", "-s", "-t", "-z", "--cached", "--others", "--exclude-standard")
_UNTRACKED = "?"


@dataclass(frozen=True)
class FileListing:
    """Tracked paths, untracked-not-ignored paths, and the mode and blob id of each tracked path, all repo-relative."""

    tracked: tuple[str, ...]
    untracked: tuple[str, ...]
    modes: dict[str, str]
    blobs: dict[str, str] = field(default_factory=dict)

    @property
    def visible(self) -> tuple[str, ...]:
        """Every path git knows or would add: tracked, then untracked."""
        return self.tracked + self.untracked


def parse(output: str) -> FileListing:
    """The listing in `git ls-files -s -t -z --cached --others` output; a path may hold spaces or a tab."""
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
        if path not in modes:  # a conflicted path is listed once per stage
            tracked.append(path)
            modes[path], blobs[path] = fields.split(" ")[:2]
    return FileListing(tuple(tracked), tuple(untracked), modes, blobs)


def under(paths: tuple[str, ...], folder: str) -> list[str]:
    """The `paths` equal to `folder` or below it (git's directory pathspec)."""
    return [p for p in paths if p == folder or p.startswith(f"{folder}/")]
