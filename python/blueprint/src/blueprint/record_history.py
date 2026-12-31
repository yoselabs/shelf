from __future__ import annotations

import subprocess
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from blueprint import escape_scan

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable


class History:
    def __init__(self, repo: Path, *, blobs: Callable[[Path, str, Iterable[str]], Iterable[tuple[str, bytes]]] = escape_scan.blobs) -> None:
        self.repo = repo
        self.blobs = blobs

    @cached_property
    def base(self) -> str | None:
        return escape_scan.base_of(self.repo)

    @cached_property
    def moved(self) -> dict[str, str]:
        return escape_scan.renamed(self.repo, self.base) if self.base else {}

    def read(self, record: str) -> str | None:
        return escape_scan.file_at(self.repo, self.base, record) if self.base else None

    @contextmanager
    def tree(self) -> Generator[Path, None, None]:
        if self.base is None:
            message = "no base to measure"
            raise ValueError(message)
        listed = subprocess.run(["git", "ls-tree", "-r", "-z", self.base], cwd=self.repo, capture_output=True, check=True, timeout=120)
        modes = {
            name: meta.split()[0]
            for entry in listed.stdout.decode(errors="surrogateescape").split("\0")
            if entry
            for meta, _, name in [entry.partition("\t")]
        }
        with TemporaryDirectory(prefix="blueprint-base-") as folder:
            root = Path(folder).resolve()
            paths = [name for name, mode in modes.items() if mode in {"100644", "100755", "120000"}]
            for name, data in self.blobs(self.repo, self.base, paths):
                path = root / name
                if not path.resolve().is_relative_to(root):
                    message = f"base path leaves its snapshot: {name}"
                    raise ValueError(message)
                path.parent.mkdir(parents=True, exist_ok=True)
                if modes[name] == "120000":
                    target = data.decode(errors="surrogateescape")
                    if not (path.parent / target).resolve().is_relative_to(root):
                        message = f"base symlink leaves its snapshot: {name}"
                        raise ValueError(message)
                    path.symlink_to(target)
                else:
                    path.write_bytes(data)
                    path.chmod(0o755 if modes[name] == "100755" else 0o644)
            yield root
