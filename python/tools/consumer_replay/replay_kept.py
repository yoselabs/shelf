from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import consumer_smoke
import replay_scratch

if TYPE_CHECKING:
    from collections.abc import Generator

    from replay_model import ConsumerResult, Trial


@contextmanager
def slot(repo: Path) -> Generator[Path | None]:
    key = hashlib.sha256(os.fsencode(repo.resolve())).hexdigest()[:24]
    folder = replay_scratch.scratch_root() / f"kept-{key}"
    folder.mkdir(exist_ok=True)
    with (folder / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        yield folder


def content(tree: Path) -> str:
    with tempfile.TemporaryDirectory(dir=tree.parent) as tmp:
        env = {**consumer_smoke.clean_env(), "GIT_INDEX_FILE": str(Path(tmp) / "index")}

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", *args], cwd=tree, env=env, check=True, capture_output=True, text=True, timeout=consumer_smoke.TIMEOUT
            ).stdout.strip()

        git("read-tree", "HEAD")
        git("add", "-A", "--", ".")
        return git("write-tree")


def tooling(trial: Trial) -> str:
    base = Path(__file__).resolve().parent
    paths = sorted(
        path
        for directory in (base, base.parent / "consumer_smoke", base.parent / "workspace", base.parent / "release_blueprint")
        for path in directory.glob("*.py")
    )
    config = trial.commands.config
    digest = hashlib.sha256()
    for path in paths:
        digest.update(os.fsencode(path.relative_to(base.parent)))
        digest.update(path.read_bytes())
    if config is not None:
        digest.update(config.read_bytes())
    digest.update(json.dumps([trial.consumer.project, trial.commands.check, trial.commands.steps, trial.limit]).encode())
    return digest.hexdigest()


def identity(repo: Path, trial: Trial, commit: str) -> dict[str, str]:
    found = trial.candidate
    return {
        "sha": found.sha,
        "version": found.version,
        "tag": found.tag,
        "tag_commit": consumer_smoke.git(found.path, "rev-parse", f"{found.tag}^{{commit}}").stdout.strip(),
        "consumer_commit": commit,
        "consumer_repo": str(repo.resolve()),
        "tooling": tooling(trial),
    }


def valid(folder: Path, repo: Path, expected: dict[str, str]) -> bool:
    marker, tree = folder / "valid.json", folder / "tree"
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        if not (tree / ".git").is_file():
            return False
        common = consumer_smoke.git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
        origin = consumer_smoke.git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
        head = consumer_smoke.git(tree, "rev-parse", "HEAD").stdout.strip()
        return common == origin and head == expected["consumer_commit"] and data == {**expected, "content": content(tree)}
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def invalidate(folder: Path) -> None:
    try:
        (folder / "valid.json").unlink()
    except FileNotFoundError:
        pass


def uninterrupted(result: ConsumerResult) -> bool:
    return not any(step["exit"] in {124, 130} or step.get("survivors") for step in result["steps"])


def publish(folder: Path, expected: dict[str, str]) -> None:
    data = {**expected, "content": content(folder / "tree")}
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False, encoding="utf-8") as out:
        json.dump(data, out, sort_keys=True)
        out.flush()
        os.fsync(out.fileno())
        temporary = Path(out.name)
    temporary.replace(folder / "valid.json")
