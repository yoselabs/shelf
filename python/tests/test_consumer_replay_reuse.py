from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tests.test_consumer_replay import commands, consumers, fake_shelf
from tests.test_consumer_smoke import fake_consumer
from tests.test_release_check import commit, git, write
from tests.test_release_equivalence import hermetic_git, repo
from tools.consumer_replay import consumer_replay as cr
from tools.consumer_replay import replay_reuse
from tools.release_blueprint import release_records

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["hermetic_git", "repo"]


def record(sha: str, consumer_commit: str) -> cr.Record:
    return {
        "sha": sha,
        "ref": "HEAD",
        "version": "1.1.0",
        "tag": "blueprint-v1.1.0",
        "green": True,
        "consumers": {"a2kay": {"commit": consumer_commit, "steps": [], "flags": []}},
        "at": "",
    }


@pytest.fixture
def trial(tmp_path: Path, repo: Path) -> tuple[Path, str, str]:
    root = tmp_path / "consumers"
    root.mkdir()
    consumer = fake_consumer(root, "a2kay")
    assert repo == tmp_path / "shelf"
    for name in ("blueprint", "child", "other"):
        manifest = tmp_path / f"shelf/packages/{name}/pyproject.toml"
        write(
            repo,
            f"packages/{name}/pyproject.toml",
            manifest.read_text().replace("[project]\n", '[project]\nreadme="README.md"\n', 1)
            + '\n[build-system]\nrequires=["hatchling"]\nbuild-backend="hatchling.build"\n'
            + f'\n[tool.hatch.build.targets.wheel]\npackages=["src/{name}"]\n',
        )
        write(repo, f"packages/{name}/src/{name}/__init__.py", "x = 1\n")
        write(repo, f"packages/{name}/README.md", "installed description\n")
    write(repo, ".config/consumer-replay/consumers.toml", '[[consumer]]\nname="a2kay"\nproject="backend"\n')
    write(repo, "frontend/pnpm-workspace.yaml", 'packages: ["*"]\n')
    write(repo, "frontend/widget/package.json", '{"name":"widget","version":"1.0.0"}\n')
    write(repo, "frontend/widget/src/index.ts", "export const x = 1;\n")
    for tool in ("consumer_replay/replay_trial.py", "release_blueprint/installed_content.py", "workspace/__init__.py"):
        write(repo, f"tools/{tool}", "x = 1\n")
    commit(repo, "packaged trial")
    before = git(repo, "rev-parse", "HEAD")
    cr.write_record(repo, record(before, git(consumer, "rev-parse", "HEAD")))
    write(repo, ".config/settings.toml", 'setting = "changed"\n')
    commit(repo, "settings only")
    return root, before, git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize("clone_verdict", [False, True])
def test_green_trial_is_reused_after_upgrade_without_running_a_gate(
    repo: Path, trial: tuple[Path, str, str], tmp_path: Path, *, clone_verdict: bool
) -> None:
    root, before, after = trial
    if clone_verdict:
        path = tmp_path / cr.record_path(repo, before).relative_to(tmp_path)
        original = json.loads(path.read_text(encoding="utf-8"))
        original["consumers"]["a2kay"]["check_source"] = "apply-clean-clone"
        original["consumers"]["a2kay"]["steps"] = [{"name": "apply", "exit": 0}, {"name": "plan-after", "exit": 0}]
        path.write_text(json.dumps(original), encoding="utf-8")
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(after, git(root / "a2kay", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == ["upgrade"]
    assert found.get("reused_from") == before
    cr.write_record(repo, found)
    assert cr.record_problem(repo, after) is None


@pytest.mark.parametrize("invalid", ["missing-commit", "moved", "reused", "extra-consumer", "preview", "partial", "red"])
def test_only_original_green_trials_for_the_current_consumer_commits_are_sources(
    repo: Path, trial: tuple[Path, str, str], invalid: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    root, before, after = trial
    path = tmp_path / "shelf" / ".blueprint-replay" / f"{before}.json"
    data = json.loads(path.read_text())
    if invalid == "missing-commit":
        data["consumers"]["a2kay"].pop("commit")
    elif invalid == "moved":
        data["consumers"]["a2kay"]["commit"] = "0" * 40
    elif invalid == "reused":
        data["reused_from"] = "0" * 40
    elif invalid == "extra-consumer":
        data["consumers"]["extra"] = data["consumers"]["a2kay"]
    elif invalid == "red":
        data["green"] = False
    else:
        path.unlink()
        path = tmp_path / "shelf" / ".blueprint-replay" / f"{before}.{invalid}.json"
    path.write_text(json.dumps(data))
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(after, git(root / "a2kay", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == ["trial"]
    assert "reused_from" not in found
    assert "full trial" in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["quick-red", "moved-during-check", "fetch-failed"])
def test_a_failed_upgrade_or_a_consumer_that_moves_falls_back_to_a_full_trial(
    repo: Path, trial: tuple[Path, str, str], failure: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root, _, after = trial
    modes: list[str] = []
    consumer = root / "a2kay"
    if failure == "fetch-failed":
        git(consumer, "remote", "set-url", "origin", str(consumer / "absent"))

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        result = record(after, git(consumer, "rev-parse", "HEAD"))
        if mode == "upgrade" and failure == "quick-red":
            result["green"] = False
            result["consumers"]["a2kay"]["flags"] = ["pin did not move"]
        if mode == "upgrade" and failure == "moved-during-check":
            write(consumer, "moved.txt", "new main\n")
            commit(consumer, "main moved")
            git(consumer, "push", "-q", "origin", "main")
        return result

    found = replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == (["trial"] if failure == "fetch-failed" else ["upgrade", "trial"])
    assert "reused_from" not in found
    output = capsys.readouterr().out
    assert "full trial" in output
    assert ("pin did not move" if failure == "quick-red" else "a2kay") in output


def test_sources_are_discovered_in_other_worktrees(repo: Path, trial: tuple[Path, str, str], tmp_path: Path) -> None:
    root, before, after = trial
    other = tmp_path / "another-tree"
    git(repo, "worktree", "add", "--detach", str(other), before)
    destination = other / ".blueprint-replay"
    destination.mkdir()
    source = tmp_path / "shelf" / ".blueprint-replay" / f"{before}.json"
    source.rename(destination / f"{before}.json")

    def execute(mode: str) -> cr.Record:
        return record(after, git(root / "a2kay", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert found.get("reused_from") == before
    assert other in release_records.worktrees(repo)


def test_upgrade_checks_apply_plan_and_pin_but_never_gate(tmp_path: Path) -> None:
    root = tmp_path / "consumers"
    root.mkdir()
    fake_consumer(root, "a2kay")
    result = cr.replay(
        fake_shelf(tmp_path),
        "HEAD",
        consumers("a2kay"),
        root,
        replace(commands(tmp_path, "ok", check_exit=99), mode="upgrade"),
    )
    assert result["green"]
    assert [step["name"] for step in result["consumers"]["a2kay"]["steps"]] == ["plan", "apply", "plan-after"]


def test_upgrade_commands_use_the_preview_verification_seam(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    for name in ("blueprint", "any-knowledge"):
        (tmp_path / "packages" / name).mkdir(parents=True)
        (tmp_path / "packages" / name / "pyproject.toml").write_text("")
    candidate = cr.Candidate(tmp_path, "a" * 40, "1.0.0", "blueprint-v1.0.0")
    assert cr.real_commands(mode="upgrade").engine(candidate)[-1].endswith("preview_apply.py")


@pytest.mark.parametrize("option", ["fresh", "preview", "custom", "named", "normal"])
def test_only_a_normal_full_config_cli_run_can_reuse_a_trial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, option: str) -> None:
    config = tmp_path / "consumers.toml"
    config.write_text('[[consumer]]\nname="a2kay"\nproject="backend"\n[[consumer]]\nname="ogy"\nproject="."\n')
    monkeypatch.setattr(cr, "CONFIG", config)
    monkeypatch.setattr(cr, "SHELF", tmp_path)

    def install_signal(number: int, callback: object) -> None:
        pass

    monkeypatch.setattr(cr.signal, "signal", install_signal)
    modes: list[str] = []
    sought: list[str] = []
    selections: list[list[str]] = []

    def execute(shelf: Path, ref: str, selected: list[cr.Consumer], root: Path, commands: cr.Commands) -> cr.Record:
        assert commands.fresh is (option == "fresh")
        assert commands.config is not None
        selections.append([c.name for c in selected])
        modes.append(commands.mode)
        return record("a" * 40, "b" * 40)

    def reuse(shelf: Path, ref: str, selected: list[cr.Consumer], root: Path, run: object) -> cr.Record:
        sought.append(ref)
        return record("a" * 40, "b" * 40)

    monkeypatch.setattr(cr, "replay", execute)
    monkeypatch.setattr(cr.replay_reuse, "run", reuse)
    argv = ["--ref", "chosen"]
    if option in {"fresh", "preview"}:
        argv.append(f"--{option}")
    if option == "custom":
        custom = tmp_path / "custom.toml"
        custom.write_text(config.read_text())
        argv.extend(["--config", str(custom)])
    if option == "named":
        argv.extend(["--consumer", "ogy"])
    assert cr.main(argv) == 0
    assert sought == (["chosen"] if option == "normal" else [])
    assert modes == ([] if option == "normal" else ["preview" if option == "preview" else "trial"])
    if option != "normal":
        expected = ["ogy"] if option == "named" else ["a2kay", "ogy"] if option in {"custom", "preview"} else ["a2kay"]
        assert selections == [expected]
    if option in {"custom", "named"}:
        assert (tmp_path / cr.RECORD_DIR / ("a" * 40 + ".partial.json")).is_file()


def test_real_code_changes_explain_the_full_trial(repo: Path, trial: tuple[Path, str, str], capsys: pytest.CaptureFixture[str]) -> None:
    root, _, _ = trial
    write(repo, "packages/blueprint/src/blueprint/__init__.py", "x = 2\n")
    commit(repo, "real code")
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(git(repo, "rev-parse", "HEAD"), git(root / "a2kay", "rev-parse", "HEAD"))

    replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == ["trial"]
    assert "__init__.py" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        ("packages/blueprint/tests/test_new.py", "assert True\n", "upgrade"),
        ("tests/test_new.py", "assert True\n", "upgrade"),
        ("docs/notes.md", "notes\n", "upgrade"),
        ("tools/unrelated.py", "changed\n", "upgrade"),
        ("tools/consumer_replay/replay_trial.py", "x = 2\n", "trial"),
        ("tools/release_blueprint/installed_content.py", "x = 2\n", "trial"),
        ("tools/workspace/__init__.py", "x = 2\n", "trial"),
        ("packages/child/src/child/__init__.py", "x = 2\n", "trial"),
        ("packages/other/src/other/data/new.json", "{}\n", "trial"),
        ("packages/child/README.md", "changed installed description\n", "trial"),
        ("packages/other/LICENSE", "changed license\n", "trial"),
        ("packages/other/notes.md", "conservatively counted\n", "trial"),
        ("packages/other/CHANGELOG.md", "release notes\n", "upgrade"),
        ("packages/other/changes/new.md", "- release notes\n", "upgrade"),
        ("packages/other/src/other/changes/new.md", "installed data\n", "trial"),
        ("tools/changelog/changelog.py", "x = 2\n", "trial"),
        ("uv.lock", "version = 2\n", "trial"),
        ("uv.toml", 'override-dependencies = ["child==2"]\n', "trial"),
        (".python-version", "3.12\n", "trial"),
        ("frontend/widget/src/index.ts", "export const x = 2;\n", "trial"),
        (".config/consumer-replay/consumers.toml", '[[consumer]]\nname="a2kay"\nproject="other"\n', "trial"),
    ],
)
def test_trial_reuse_follows_installed_content(repo: Path, trial: tuple[Path, str, str], path: str, text: str, expected: str) -> None:
    root, before, _ = trial
    write(repo, path, text)
    commit(repo, "candidate")
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(git(repo, "rev-parse", "HEAD"), git(root / "a2kay", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == [expected]
    assert found.get("reused_from") == (before if expected == "upgrade" else None)


@pytest.mark.parametrize(("path", "expected"), [("pyproject.toml", "upgrade"), ("packages/blueprint/pyproject.toml", "trial")])
def test_only_workspace_manifest_settings_are_projected(repo: Path, trial: tuple[Path, str, str], path: str, expected: str) -> None:
    root, before, _ = trial
    manifest = repo / path
    write(repo, path, manifest.read_text() + "\n[tool.ruff]\nline-length=100\n")
    commit(repo, "lint settings")
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(git(repo, "rev-parse", "HEAD"), git(root / "a2kay", "rev-parse", "HEAD"))

    found = replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == [expected]
    assert found.get("reused_from") == (before if expected == "upgrade" else None)


def test_member_local_dependency_inputs_cannot_reuse_a_trial(repo: Path, trial: tuple[Path, str, str]) -> None:
    root, _, _ = trial
    manifest = repo / "packages/blueprint/pyproject.toml"
    write(repo, "packages/blueprint/pyproject.toml", manifest.read_text() + '\n[tool.uv.sources]\nchild={path="vendor/child"}\n')
    write(repo, "packages/blueprint/vendor/child/data.json", "{}\n")
    commit(repo, "local dependency trial")
    before = git(repo, "rev-parse", "HEAD")
    cr.write_record(repo, record(before, git(root / "a2kay", "rev-parse", "HEAD")))
    write(repo, "packages/blueprint/vendor/child/data.json", '{"changed":true}\n')
    commit(repo, "local dependency changed")
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(git(repo, "rev-parse", "HEAD"), git(root / "a2kay", "rev-parse", "HEAD"))

    replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == ["trial"]


def test_unreadable_content_requires_a_full_trial(repo: Path, trial: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    root, _, after = trial
    original = release_records.git
    modes: list[str] = []

    def unreadable(directory: Path, *args: str) -> str:
        if args[0] == "ls-tree":
            msg = "unreadable trial content"
            raise OSError(msg)
        return original(directory, *args)

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(after, git(root / "a2kay", "rev-parse", "HEAD"))

    monkeypatch.setattr(release_records, "git", unreadable)
    replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == ["trial"]


@pytest.mark.parametrize("change", ["version", "dependency", "move", "mode", "build-config", "metadata", "new-member"])
def test_installed_metadata_and_paths_require_a_new_trial(repo: Path, trial: tuple[Path, str, str], tmp_path: Path, change: str) -> None:
    root, _, _ = trial
    assert repo == tmp_path / "shelf"
    manifest = tmp_path / "shelf/packages/blueprint/pyproject.toml"
    module = tmp_path / "shelf/packages/blueprint/src/blueprint/__init__.py"
    if change == "version":
        write(repo, "packages/blueprint/pyproject.toml", manifest.read_text().replace('version = "1.0.0"', 'version = "1.1.0"'))
    elif change == "dependency":
        write(repo, "packages/blueprint/pyproject.toml", manifest.read_text().replace("child[fast]>=1.0.0", "child[fast]>=1.1.0"))
    elif change == "move":
        module.rename(module.with_name("moved.py"))
    elif change == "mode":
        module.chmod(0o755)
    elif change == "build-config":
        write(repo, "packages/blueprint/pyproject.toml", manifest.read_text() + '\n[tool.hatch.build.hooks.custom]\npath="hook.py"\n')
    elif change == "new-member":
        write(repo, "packages/new/pyproject.toml", manifest.read_text().replace('name = "blueprint"', 'name = "new"'))
        write(repo, "packages/new/README.md", "new member\n")
        write(repo, "packages/new/src/blueprint/__init__.py", "x = 1\n")
    else:
        write(repo, "packages/blueprint/README.md", "changed installed description\n")
    commit(repo, change)
    modes: list[str] = []

    def execute(mode: str) -> cr.Record:
        modes.append(mode)
        return record(git(repo, "rev-parse", "HEAD"), git(root / "a2kay", "rev-parse", "HEAD"))

    replay_reuse.run(repo, "HEAD", consumers("a2kay"), root, execute)
    assert modes == ["trial"]
