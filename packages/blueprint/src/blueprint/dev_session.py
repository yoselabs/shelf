"""The dev session a repo declares (`.config/dev.toml`, the `any-dev` package): what blueprint renders for it and where the rows read it.

Blueprint never runs the servers (a judge that is also the supervisor cannot be swapped out): it renders the `dev` recipe that calls
`any_dev`, the one line an agent reads, and the rows judge the surfaces around the spec. The spec is read as plain TOML: `any_dev` is
never imported here.
"""

from __future__ import annotations

from pathlib import Path

from blueprint import parts_folder

SPEC = ".config/dev.toml"
AGENTS_LINE = (
    "Run the app: `just dev up` (prints the urls; `just dev stop` when done). Never start a server another way, never pass a port."
)
_RECIPE = Path(__file__).resolve().parent / "just" / "dev.just"


def declared(repo: Path) -> bool:
    """Whether the repo declares a dev session: `.config/dev.toml` is a file."""
    return (repo / SPEC).is_file()


def parts(repo: Path) -> dict[str, str]:
    """`{part path: text}`: the `dev` recipe part of a repo that declares a session, nothing for any other."""
    return {f"{parts_folder.FOLDER}/dev.just": _RECIPE.read_text()} if declared(repo) else {}
