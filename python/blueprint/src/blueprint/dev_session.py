from __future__ import annotations

from pathlib import Path

from blueprint import parts_folder

SPEC = ".config/dev.toml"
AGENTS_LINE = (
    "Run the app: `just dev up` (prints the urls; `just dev stop` when done). Never start a server another way, never pass a port."
)
_RECIPE = Path(__file__).resolve().parent / "just" / "dev.just"


def declared(repo: Path) -> bool:
    return (repo / SPEC).is_file()


def parts(repo: Path) -> dict[str, str]:
    return {f"{parts_folder.FOLDER}/dev.just": _RECIPE.read_text()} if declared(repo) else {}
