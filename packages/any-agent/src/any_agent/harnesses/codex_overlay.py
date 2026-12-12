"""One isolated Codex home's lifetime: authentication and session links, never copied user configuration."""

import tempfile
from pathlib import Path


class CodexOverlay:
    def __init__(self, real_home: Path) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="codex-exec-")
        self.root = Path(self._temp.name)
        try:
            # This creates only a link. Do not stat, open, resolve, or copy its credential target.
            (self.root / "auth.json").symlink_to(real_home / "auth.json")
            # Keep transcripts/resume storage in its original location; deleting this home removes only these links.
            for name in ("sessions", "archived_sessions"):
                target = real_home / name
                target.mkdir(parents=True, exist_ok=True)
                (self.root / name).symlink_to(target, target_is_directory=True)
        except BaseException:
            self.cleanup()
            raise

    def cleanup(self) -> None:
        self._temp.cleanup()
