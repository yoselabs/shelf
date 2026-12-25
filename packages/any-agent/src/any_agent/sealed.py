import tempfile
from pathlib import Path


class SealedDir:
    def __init__(self, prefix: str) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix=prefix)
        self.path = Path(self._temp.name)

    def cleanup(self) -> None:
        self._temp.cleanup()
