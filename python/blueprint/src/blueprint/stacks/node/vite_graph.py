from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from blueprint.concerns.stacks.profile_data import PROFILE_DIR, load_profiles
from blueprint.profile import load_state, manifest_profile
from blueprint.stacks.node.design_rules.node_sources import tokens
from blueprint.stacks.node.settings import VITE_CONFIGS

if TYPE_CHECKING:
    from pathlib import Path


def _public_directory(path: Path, option: str, default: str) -> str:
    lexemes = tokens(path.read_text(encoding="utf-8"))
    starts = [at + 2 for at in range(len(lexemes) - 1) if lexemes[at : at + 2] == ["export", "default"]]
    starts += [at + 4 for at in range(len(lexemes) - 3) if lexemes[at : at + 4] == ["module", ".", "exports", "="]]
    if len(starts) != 1:
        return default
    at = starts[0]
    if lexemes[at : at + 2] == ["defineConfig", "("]:
        at += 2
    if lexemes[at : at + 1] != ["{"]:
        return default
    depth = 0
    for index in range(at, len(lexemes) - 3):
        token = lexemes[index]
        if depth == 1 and token.strip("'\"") == option and lexemes[index + 1] == ":" and lexemes[index + 3] in {",", "}"}:
            value = lexemes[index + 2]
            if value == "false":
                return ""
            if value.startswith(("'", '"')):
                literal = ast.literal_eval(value)
                return literal if isinstance(literal, str) else default
            return default
        depth += int(token in {"{", "[", "("}) - int(token in {"}", "]", ")"})
        if depth == 0:
            break
    return default


def public_directories(repo: Path) -> tuple[Path, ...]:
    roots = [repo / folder for framework, folder in manifest_profile(repo, load_state(repo)).frameworks if framework == "vite"]
    if not roots:
        return ()
    rule = load_profiles(PROFILE_DIR / "frameworks")["vite"].roles["architecture"].config[0]
    default = str(rule["public-directory"])
    option = str(rule["public-directory-option"])
    directories: list[Path] = []
    for root in roots:
        config = next((root / name for name in VITE_CONFIGS if (root / name).is_file()), None)
        directory = _public_directory(config, option, default) if config else default
        if directory:
            directories.append((root / directory).resolve())
    return tuple(directories)
