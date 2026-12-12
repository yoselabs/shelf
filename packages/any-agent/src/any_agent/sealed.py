"""The sealed launch: a completion with tool use blocked and ambient configuration excluded.

A sealed launch has no usable tools or ambient configuration. Claude removes tools; Codex disables optional tools and installs a
failure-blocking denial hook for remaining calls. Each harness maps this to its CLI's flags; this module holds the empty directory
the child runs in, so a project's own instruction files (CLAUDE.md, AGENTS.md, .mcp.json) are never found from cwd.
"""

import tempfile
from pathlib import Path


class SealedDir:
    """An empty directory one sealed launch runs in, removed by `cleanup`."""

    def __init__(self, prefix: str) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix=prefix)
        self.path = Path(self._temp.name)

    def cleanup(self) -> None:
        self._temp.cleanup()
