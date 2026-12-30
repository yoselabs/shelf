from __future__ import annotations

import base64
import json
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files, escape_scan
from blueprint.construct_rules import counted
from blueprint.tools import uv_interpreter

if TYPE_CHECKING:
    from collections.abc import Iterable

    from blueprint.escape_scan import Key

RECORD = ".config/constructs.json"
_NAMED = 3
_TIMEOUT = 300.0
_WORKER = "import sys; sys.path.insert(0, sys.argv[1]); from blueprint import construct_rules; construct_rules.answer()"
RULES = ("broad-except", "suppress-broad", "cast", "any", "test-skip", "test-xfail", "patch-own")


def own_packages(paths: Iterable[str]) -> frozenset[str]:
    folders = {PurePosixPath(p).parent for p in paths if PurePosixPath(p).name == "__init__.py"}
    tops = {f.name for f in folders if f.parent not in folders}
    return frozenset(tops - {"tests", "test", ""})


def _python_files(repo: Path) -> list[str]:
    files = code_files.listed(repo, code_files.PYTHON)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return files


def _judged_by_the_target(repo: Path, files: list[tuple[str, bytes]], own: frozenset[str]) -> Counter[Key]:
    names = ", ".join(path for path, _ in files[:_NAMED])
    refused = f"cannot count the constructs of {names}: this Python does not parse it"
    interpreter = uv_interpreter.of_the_repo(repo, refused)
    asked = json.dumps({"own": sorted(own), "files": [[path, base64.b64encode(data).decode()] for path, data in files]})
    done = stream_proc.completed(
        [interpreter.path, "-I", "-c", _WORKER, str(Path(__file__).parents[1])],
        input=asked,
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode:
        message = f"{refused}, and neither does {interpreter.version}: {done.stderr.strip().splitlines()[-1:]}"
        raise ValueError(message)
    return Counter({(rule, path): n for rule, path, n in json.loads(done.stdout)})


def _tallied(repo: Path, files: Iterable[tuple[str, bytes]], own: frozenset[str]) -> Counter[Key]:
    out: Counter[Key] = Counter()
    unparsed: list[tuple[str, bytes]] = []
    for path, data in files:
        try:
            out += counted(path, data, own)
        except (SyntaxError, ValueError):
            unparsed.append((path, data))
    return out + _judged_by_the_target(repo, unparsed, own) if unparsed else out


def measure(repo: Path) -> Counter[Key]:
    files = _python_files(repo)
    return _tallied(repo, ((path, (repo / path).read_bytes()) for path in escape_scan.judged_paths(repo, files)), own_packages(files))


def at_commit(repo: Path, commit: str, paths: Iterable[str]) -> Counter[Key]:
    own = own_packages(_python_files(repo))
    return _tallied(repo, escape_scan.blobs(repo, commit, code_files.authored(list(paths), repo)), own)
