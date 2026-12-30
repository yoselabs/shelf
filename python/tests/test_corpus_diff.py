import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from tests import test_release_check as base
from tests.test_release_check import commit, git
from tools.corpus_diff import corpus_diff

hermetic_git = base.hermetic_git


def test_corpus_includes_ogy_without_the_held_consumers() -> None:
    names = tomllib.loads(corpus_diff.CORPUS.read_text(encoding="utf-8"))["repos"]
    assert "ogy" in names
    assert not {"fda-docs-agent", "iorlas-delegate"} & set(names)


def test_origin_main_is_exported_before_either_engine_judges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    consumer = tmp_path / "ogy"
    consumer.mkdir()
    corpus = tmp_path / "corpus.toml"
    corpus.write_text('repos = ["ogy"]\n', encoding="utf-8")
    exported: list[tuple[Path, str]] = []

    def snapshot(repo: Path, into: Path) -> None:
        exported.append((repo, "origin/main"))
        into.mkdir()
        (into / "marker").write_text("remote main", encoding="utf-8")

    def judge(jobs: list[tuple[Path, Path]]) -> list[dict[str, str]]:
        assert len(jobs) == 2
        assert jobs[0][1] == jobs[1][1] != consumer
        assert (jobs[0][1] / "marker").read_text(encoding="utf-8") == "remote main"
        return [{"x": "passing"}, {"x": "passing"}]

    monkeypatch.setattr(corpus_diff, "export_consumer", snapshot)

    def engine_source(repo: Path, rev: str, into: Path) -> Path:
        return tmp_path

    monkeypatch.setattr(corpus_diff, "export_src", engine_source)
    monkeypatch.setattr(corpus_diff, "audit_all", judge)
    assert corpus_diff.main(["--base", "old", "--corpus", str(corpus), "--root", str(tmp_path)]) == 0
    assert exported == [(consumer, "origin/main")]
    assert "unchanged: 1 of 1" in capsys.readouterr().out


@pytest.mark.parametrize("text", ["[settings]\nremoved_option = true\n", "[profile]\nremoved_option = true\n", "[broken"])
def test_candidate_rejects_consumer_config_breaks_without_an_external_checkout(tmp_path: Path, text: str) -> None:
    src = corpus_diff.package_path(corpus_diff.repository(Path(__file__).parents[1]), "blueprint") / "src"
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config/blueprint.toml").write_text(text, encoding="utf-8")
    assert corpus_diff.finish(corpus_diff.start(src, tmp_path)) is None


@pytest.mark.parametrize("name", ["a2kay", "ogy"])
def test_release_corpus_requires_the_active_consumers_config(tmp_path: Path, name: str) -> None:
    src = corpus_diff.package_path(corpus_diff.repository(Path(__file__).parents[1]), "blueprint") / "src"
    repo = tmp_path / name
    repo.mkdir()
    assert corpus_diff.finish(corpus_diff.start(src, repo)) is None
    (repo / ".config").mkdir()
    (repo / ".config/blueprint.toml").write_text('[profile]\nstacks = ["python-uv"]\n', encoding="utf-8")
    assert corpus_diff.finish(corpus_diff.start(src, repo)) is not None


def test_export_reads_origin_main_despite_local_commits_and_dirty_files(tmp_path: Path) -> None:
    repo = tmp_path / "consumer"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "marker").write_text("origin main", encoding="utf-8")
    commit(repo, "origin main")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "marker").write_text("local commit", encoding="utf-8")
    commit(repo, "local")
    (repo / "marker").write_text("dirty checkout", encoding="utf-8")
    before = git(repo, "status", "--porcelain")
    target = tmp_path / "snapshot"
    corpus_diff.export_consumer(repo, target)
    assert (target / "marker").read_text(encoding="utf-8") == "origin main"
    assert git(target, "rev-parse", "HEAD") == git(repo, "rev-parse", "origin/main")
    assert git(target, "ls-files") == "marker"
    assert git(repo, "status", "--porcelain") == before


def test_moved_names_every_row_whose_verdict_differs_or_that_one_engine_lacks() -> None:
    old = {"a": "passing", "b": "failing", "c": "passing"}
    new = {"a": "passing", "b": "passing", "d": "failing"}
    assert corpus_diff.moved(old, new) == ["b: failing -> passing", "c: passing -> absent", "d: absent -> failing"]


def test_the_report_prints_changes_and_counts_the_rest() -> None:
    results = {
        "same": ({"a": "passing"}, {"a": "passing"}),
        "worse": ({"a": "passing", "b": "passing"}, {"a": "passing", "b": "failing"}),
        "broken": None,
    }
    lines = corpus_diff.report(results, ["gone"])
    assert lines == [
        "broken: not judged (engine failed or timed out)",
        "worse: 2 -> 1 passing of 2",
        "  b: passing -> failing",
        "unchanged: 1 of 3 repos; not on this machine: gone",
    ]


def test_one_engine_against_itself_changes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shelf = Path(__file__).resolve().parent.parent
    repo = tmp_path / "corpus" / "tiny"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "tiny"\nversion = "0.1.0"\n', encoding="utf-8")
    commit(repo, "origin main")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    corpus = tmp_path / "corpus.toml"
    corpus.write_text('repos = ["tiny", "absent"]\n', encoding="utf-8")
    code = corpus_diff.main(
        ["--repo", str(shelf), "--base", "HEAD", "--head", "HEAD", "--corpus", str(corpus), "--root", str(tmp_path / "corpus")]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert out.strip() == "unchanged: 1 of 1 repos; not on this machine: absent"


def test_help_exits_zero_and_prints_usage() -> None:
    done = subprocess.run([sys.executable, "-I", "tools/corpus_diff/corpus_diff.py", "--help"], capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "usage" in done.stdout
