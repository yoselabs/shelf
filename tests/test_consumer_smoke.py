"""The consumer smoke: a real consumer's gate run against this shelf tree before a blueprint tag."""

import subprocess
import sys
from pathlib import Path

from tools.consumer_smoke import consumer_smoke

PYPROJECT = """[project]
name = "tiny"
version = "0.1.0"

[tool.uv.sources]
blueprint = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/blueprint", tag = "blueprint-v0.19.1" }
other = { git = "https://example.com/else", subdirectory = "x", tag = "v1" }
"""


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def fake_consumer(tmp_path: Path) -> Path:
    """A consumer with an origin: `origin/main` holds backend/pyproject.toml; no network."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    repo = tmp_path / "consumer"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "backend").mkdir()
    (repo / "backend" / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    return repo


def probe(code: int) -> list[str]:
    return [sys.executable, "-c", f"import sys; sys.exit({code})"]


def test_repoint_rewrites_only_shelf_sources_to_paths_under_the_shelf(tmp_path: Path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT, encoding="utf-8")
    assert consumer_smoke.repoint(pyproject, Path("/shelf")) == 1
    text = pyproject.read_text(encoding="utf-8")
    assert 'blueprint = { path = "/shelf/packages/blueprint", editable = true }' in text
    assert "example.com/else" in text


def test_a_green_gate_exits_zero_and_leaves_the_consumer_untouched(tmp_path: Path, capsys):
    consumer = fake_consumer(tmp_path)
    seen = tmp_path / "seen.txt"
    reader = [
        sys.executable,
        "-c",
        f"import pathlib; pathlib.Path({str(seen)!r}).write_text(pathlib.Path('backend/pyproject.toml').read_text())",
    ]
    assert consumer_smoke.smoke(consumer, Path("/shelf"), [reader, probe(0)]) == 0
    assert 'path = "/shelf/packages/blueprint"' in seen.read_text(encoding="utf-8")
    assert (consumer / "backend" / "pyproject.toml").read_text(encoding="utf-8") == PYPROJECT
    assert "exit 0" in capsys.readouterr().out


def test_a_failing_command_fails_the_smoke_and_the_worktree_is_removed(tmp_path: Path, capsys):
    consumer = fake_consumer(tmp_path)
    assert consumer_smoke.smoke(consumer, Path("/shelf"), [probe(3), probe(0)]) == 1
    out = capsys.readouterr().out
    assert "exit 3" in out
    assert "exit 0" in out  # every command still runs and reports
    listing = subprocess.run(["git", "-C", str(consumer), "worktree", "list"], capture_output=True, text=True, check=True).stdout
    assert len(listing.strip().splitlines()) == 1


def test_help_exits_zero_and_prints_usage():
    done = subprocess.run(
        [sys.executable, "-I", "tools/consumer_smoke/consumer_smoke.py", "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "usage" in done.stdout
