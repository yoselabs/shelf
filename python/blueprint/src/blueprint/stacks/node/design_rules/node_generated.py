from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files, config
from blueprint.profile import load_state

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

_TOKENS = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[\w$]+|[^\s]""")
_VITE_CONFIGS = frozenset(f"vite.config.{suffix}" for suffix in ("ts", "mts", "cts", "js", "mjs", "cjs"))


def _vite_outputs(path: Path) -> list[Path]:
    tokens = [token for token in _TOKENS.findall(path.read_text(encoding="utf-8")) if not token.startswith(("//", "/*"))]
    outputs: list[Path] = []
    for at in range(len(tokens) - 2):
        if tokens[at : at + 3] not in (["build", ":", "{"], ['"build"', ":", "{"], ["'build'", ":", "{"]):
            continue
        depth = 1
        for index in range(at + 3, len(tokens) - 2):
            lexeme = tokens[index]
            if lexeme == "{":
                depth += 1
            elif lexeme == "}":
                depth -= 1
            if depth == 0:
                break
            if depth == 1 and lexeme in {"outDir", '"outDir"', "'outDir'"} and tokens[index + 1] == ":":
                value = tokens[index + 2]
                if value.startswith(("'", '"')) and tokens[index + 3 : index + 4] in ([","], ["}"]):
                    outputs.append(path.parent / ast.literal_eval(value))
    return outputs


def authored(repo: Path, files: Sequence[str]) -> list[str]:
    outputs = [repo / module.build for module in load_state(repo).modules if module.build]
    outputs.extend(repo / output for output in code_files.built(repo))
    outputs.extend(repo / output for step in config.tool(repo)[0].gate.generated for output in step.outputs)
    for name in files:
        if PurePosixPath(name).name in _VITE_CONFIGS:
            outputs.extend(_vite_outputs(repo / name))
    root = repo.resolve()
    made = [output.resolve() for output in outputs if output.resolve().is_relative_to(root) and output.resolve() != root]
    return [
        name
        for name in files
        if not PurePosixPath(name).stem.endswith((".min", ".generated", ".gen"))
        and not any((repo / name).resolve().is_relative_to(output) for output in made)
    ]
