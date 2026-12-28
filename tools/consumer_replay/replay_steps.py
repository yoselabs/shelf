from __future__ import annotations

import re
import shlex
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import replay_recipes

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

FAILED_STEP = re.compile(r"^FAIL (\S.*?) \(exit -?\d+\)", re.MULTILINE)
FAILED_CLONE = re.compile(r"`just check` step (.+?) fails in a fresh clone")
FAILED_RECIPE = re.compile(r"`just check` recipe (\S+) fails in a fresh clone")
TEST_ID = re.compile(r"^FAILED (.+?)(?: - .*)?$", re.MULTILINE)
TIMED_OUT_TEST = re.compile(r"^FAILED (.+?) - .*(?:Timeout|timed out).*$", re.MULTILINE)
APPLIED = re.compile(r"^apply: applied\b[^\n]*", re.MULTILINE)
FORCED = {
    "test": "test-all",
    "lint-changed": "lint",
    "typecheck": "typecheck-all",
    "deps": "deps-all",
    "size": "size-all",
    "secrets": "secrets-all",
}


def recipe(name: str, project: str) -> str:
    if "::" in name and not re.match(r"^[^:]+:[^:]", name):
        return name
    unit, colon, step = name.partition(":")
    if not colon:
        return name
    if step.startswith(unit + "::"):
        return step
    return step if unit in {"repo", ".", "root", project} else f"{unit}::{step}"


def forced(name: str) -> str:
    prefix, sep, leaf = name.rpartition("::")
    if sep and leaf == "deps":
        return name
    return f"{prefix}{sep}{FORCED.get(leaf, leaf)}"


def failed(text: str, project: str) -> list[str]:
    names = [
        *FAILED_STEP.findall(text),
        *(n for group in FAILED_CLONE.findall(text) for n in group.split(", ")),
        *FAILED_RECIPE.findall(text),
    ]
    return list(dict.fromkeys(recipe(name, project) for name in names))


def sources(tree: Path) -> list[Path]:
    seen: list[Path] = []

    def read(path: Path) -> None:
        if path in seen or not path.is_file():
            return
        seen.append(path)
        for match in re.finditer(r"^import\?? ['\"](.+?)['\"]", path.read_text(encoding="utf-8"), re.MULTILINE):
            read(path.parent / match[1])

    read(tree / "justfile")
    return seen


def gate_text(tree: Path) -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sources(tree))


def preview_steps(tree: Path, project: str) -> list[str]:
    text = gate_text(tree)
    for name in ("check-all", "check"):
        for definition in re.finditer(rf"^{name}:(.*)$", text, re.MULTILINE):
            if match := re.search(r"\(steps(?:-all)?\s+(.+?)\)", definition[1]):
                names = [recipe(step, project) for step in shlex.split(match[1])]
                return list(dict.fromkeys(forced(step) for step in names if not excluded(step)))
    message = "no check-all/check step list"
    raise ValueError(message)


def excluded(name: str) -> bool:
    leaf = name.rsplit("::", 1)[-1]
    return leaf.startswith(("test", "generated-")) or "browser" in leaf or leaf in {"build-check", "images"}


@contextmanager
def command(tree: Path, names: Sequence[str], runner: tuple[str, ...], mode: str) -> Generator[tuple[str, ...]]:
    text = gate_text(tree)
    step = "steps-all" if re.search(r"^steps-all[ +:]", text, re.MULTILINE) else "steps"
    if runner != ("just",):
        yield (*runner, step, *names)
        return
    match = re.search(rf"^{step}[^\n]*:\n((?:[ \t]+[^\n]*\n?)+)", text, re.MULTILINE)
    if match is None or "-m gate_runner steps" not in match[1]:
        message = f"missing supported {step} recipe"
        raise ValueError(message)
    setting = "" if re.search(r"^set allow-duplicate-recipes\b", text, re.MULTILINE) else "set allow-duplicate-recipes\n"
    with tempfile.TemporaryDirectory(prefix="consumer-replay-steps-") as tmp:
        overlay = Path(tmp) / "justfile"
        runner_path = Path(tmp) / "runner"
        replay_recipes.runner(runner_path, overlay, tree)
        body = re.sub(r"--runner\s+(?:{{.*?}}|\S+)", "", match[1])
        flags = f"--all --runner {shlex.quote(str(runner_path))}" + (" --gate-slots 0" if mode == "preview" else "")
        body = body.replace("-m gate_runner steps", f"-m gate_runner steps {flags}")
        extra = replay_recipes.additions(text, names, tree)
        overlay.write_text(f"import '{tree / 'justfile'}'\n{setting}{step} +names:\n{body}\n{extra}", encoding="utf-8")
        yield ("just", "--justfile", str(overlay), "--working-directory", str(tree), step, *names)


def output(step: dict[str, object]) -> str:
    log = Path(str(step["log"])) if "log" in step else None
    if log and log.is_file():
        return log.read_text(encoding="utf-8")
    lines = step.get("tail", [])
    return "\n".join(map(str, lines)) if isinstance(lines, list) else ""


def test_ids(step: dict[str, object], name: str) -> set[str]:
    return set(TEST_ID.findall(test_log(step, name)))


def timed_out_tests(step: dict[str, object], name: str) -> set[str]:
    return set(TIMED_OUT_TEST.findall(test_log(step, name)))


def test_log(step: dict[str, object], name: str) -> str:
    logs: list[str] = []
    root = Path(str(step["gate_logs"])) if "gate_logs" in step else None
    if root and root.is_dir():
        leaf = name.rsplit("::", 1)[-1]
        paths = sorted(root.rglob("*.log"))
        exact = [path for path in paths if path.stem in {name, forced(name)}]
        matches = exact or [path for path in paths if path.stem in {leaf, forced(leaf)}]
        logs.extend(path.read_text(encoding="utf-8") for path in matches)
    return "\n".join(logs) if logs else output(step)
