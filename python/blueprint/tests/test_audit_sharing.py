from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, cast

from blueprint.model import Context, Profile
from blueprint.runner import run
from stream_proc.testing import popen_from_run

from blueprint import plugins

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import pytest
    from blueprint.testing import Repo


def _ctx(repo: Repo) -> Context:
    return Context(repo.root, Profile("library", (), (), (), None), env=repo.env)


def test_a_file_is_read_once_per_run(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("a.toml", 'x = "1"\n')
    reads: list[Path] = []
    original = Path.read_text

    def counting(self: Path, encoding: str | None = None, errors: str | None = None) -> str:
        reads.append(self)
        return original(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", counting)
    ctx = _ctx(repo)
    assert ctx.read("a.toml") == ctx.read("a.toml") == 'x = "1"\n'
    assert ctx.toml("a.toml") == {"x": "1"}
    assert ctx.read("absent.toml") is None
    assert ctx.read("absent.toml") is None
    assert [p.name for p in reads] == ["a.toml"]


def test_a_toml_answer_is_not_shared_between_callers(repo: Repo) -> None:
    repo.write("a.toml", 'x = "1"\n')
    ctx = _ctx(repo)
    ctx.toml("a.toml")["x"] = "changed"
    assert ctx.toml("a.toml") == {"x": "1"}


def test_the_shipped_plugin_manifests_parse_once_per_process(monkeypatch: pytest.MonkeyPatch) -> None:
    plugins._shipped.cache_clear()
    parsed: list[str] = []
    original = plugins.tomllib.loads

    def counting(text: str) -> dict[str, object]:
        parsed.append(text)
        return original(text)

    monkeypatch.setattr(plugins.tomllib, "loads", counting)
    first = plugins.load_plugins()
    again = plugins.load_plugins()
    assert first == again
    assert first is not again
    assert len(parsed) == len(list(plugins.PLUGIN_DIR.glob("*.toml"))) + len(list(plugins.PLUGIN_DIR.parent.glob("stacks/*/plugin.toml")))
    plugins._shipped.cache_clear()


def test_a_manifest_folder_other_than_the_shipped_one_is_read_every_time(tmp_path: Path) -> None:
    (tmp_path / "x.toml").write_text('id = "x"\ntitle = "X"\ndefault = "on"\nrows = ["x.*"]\n')
    assert set(plugins.load_plugins(tmp_path)) == {"x"}
    (tmp_path / "x.toml").write_text('id = "y"\ntitle = "Y"\ndefault = "on"\nrows = ["y.*"]\n')
    assert set(plugins.load_plugins(tmp_path)) == {"y"}


def count_children(monkeypatch: pytest.MonkeyPatch) -> list[tuple[tuple[str, ...], str]]:
    started: list[tuple[tuple[str, ...], str]] = []
    original = cast("Callable[..., subprocess.CompletedProcess[str]]", subprocess.run)

    def counting(argv: Sequence[str], *args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        started.append((tuple(argv), str(kwargs.get("cwd"))))
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", counting)

    def counting_text(argv: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return counting(argv, **{**kwargs, "text": True})

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(counting_text))
    return started


def test_a_child_process_runs_once_per_run_by_argv_and_cwd(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(repo)
    started = count_children(monkeypatch)
    first = ctx.run("git", "rev-parse", "--git-dir")
    assert first is not None
    assert ctx.run("git", "rev-parse", "--git-dir") is first
    assert ctx.run("git", "rev-parse", "--git-dir", cwd=repo.root) is not None
    assert ctx.run("git", "rev-parse", "--git-path", "hooks") is not None
    assert len(started) == 3


def test_a_missing_program_is_remembered_too(repo: Repo) -> None:
    ctx = _ctx(repo)
    assert ctx.run("no-such-program-xyz") is None
    assert ctx.memo


def test_a_fresh_run_skips_the_cache(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _ctx(repo)
    started = count_children(monkeypatch)
    ctx.run_fresh("git", "rev-parse", "--git-dir")
    ctx.run_fresh("git", "rev-parse", "--git-dir")
    assert len(started) == 2


def test_a_whole_run_starts_each_distinct_child_once(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("justfile", "check:\n    true\n")
    repo.commit()
    started = count_children(monkeypatch)
    run(repo.root, env=repo.env)
    repeated = {call for call in started if started.count(call) > 1}
    assert not repeated
