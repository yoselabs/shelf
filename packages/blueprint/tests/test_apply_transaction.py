from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from blueprint import escape_scan, findings, floor, rendered_header, shelf_sources, status, upgrade_steps
from blueprint.errors import BlueprintError

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


_PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_SOURCE = '[tool.uv.sources]\n{name} = {{git="https://github.com/yoselabs/shelf", subdirectory="packages/{name}", tag="{tag}"}}\n'
_PART = ".config/blueprint/shell.just"
_LEGACY_IMPORT = f"import '{_PART}'\n\nmine:\n    echo mine\n"


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _stale_pin_and_a_legacy_part(repo: Repo, package: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v2")
    repo.write("pyproject.toml", _PY + _SOURCE.format(name=package, tag="blueprint-v1"))
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write(_PART, "scripts:\n    echo old\n")
    repo.write("justfile", _LEGACY_IMPORT)
    repo.commit()
    repo.write("notes.txt", "the owner's untracked file\n")


def _approve(repo: Repo) -> int:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.apply(repo.root, repo.env, status.build(repo.root, repo.env, planned.run, planned.fixable).digest)


def test_an_apply_that_fails_at_uv_lock_leaves_the_whole_tree_as_it_was(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    before = _tree(repo.root)
    status_before = repo.git("status", "--porcelain")

    def dead_index(argv: tuple[str, ...], **_kwargs: object) -> None:
        message = f"{' '.join(argv)}: no route to the index"
        raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", dead_index)
    assert _approve(repo) != 0
    assert _tree(repo.root) == before
    assert repo.git("status", "--porcelain") == status_before


@pytest.mark.slow(budget=35, reason="plan a real repo and roll back a failing pinned render; loaded Linux measured 27.4 CPU s")
def test_an_apply_restores_files_it_deleted_and_folders_it_made(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)

    def refuse_the_render(argv: tuple[str, ...], **_kwargs: object) -> None:
        if "gate" in argv:
            message = "the pinned blueprint cannot start"
            raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", refuse_the_render)
    before = _tree(repo.root)
    assert _approve(repo) == 1
    assert _tree(repo.root) == before
    assert (repo.root / _PART).is_file()
    assert "wrote" not in capsys.readouterr().out


def test_the_last_write_of_an_apply_is_the_pinned_blueprints_render(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)
    calls: list[tuple[str, ...]] = []

    def record(argv: tuple[str, ...], **_kwargs: object) -> None:
        calls.append(argv)
        if "gate" in argv:
            (repo.root / ".config/blueprint/base.just").write_text("# by the pinned engine\n")

    monkeypatch.setattr(upgrade_steps, "run_process", record)
    assert _approve(repo) in {0, 1}
    assert calls[-1] == ("uv", "run", "--frozen", "blueprint", "gate", "render")
    assert ("uv", "lock") in calls
    assert (repo.root / ".config/blueprint/base.just").read_text() == "# by the pinned engine\n"


def test_a_repo_that_pins_no_blueprint_is_not_rendered_by_a_second_engine(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda argv, **_kwargs: calls.append(argv))
    assert _approve(repo) in {0, 1}
    assert not any("gate" in argv for argv in calls)


_PINNED_BODY = "# by the pinned engine\n"
_PINNED_ENGINE = """#!/bin/sh
# the pinned blueprint: `uv run --frozen blueprint gate render [--check]`; its render of base.just is not the running engine's
if [ "$1" != run ]; then exit 0; fi
part=.config/blueprint/base.just
render() {{ printf '%s\\n%s\\n' '# rendered by `blueprint gate render` sha256={digest}: never edit' '# by the pinned engine'; }}
case " $* " in
*" --check "*)
    [ "$(cat $part 2>/dev/null)" = "$(render)" ] && exit 0
    echo "render: 1 difference(s) from what the blueprint renders:" >&2
    echo "  $part: differs from what the blueprint renders (never hand-edit it; put the change in your own justfile)" >&2
    echo >&2
    echo "Run \\`uv run blueprint gate render\\` and commit the result." >&2
    exit 1 ;;
*) mkdir -p .config/blueprint; render > $part ;;
esac
"""


def _pin_differs_from_the_running_engine(repo: Repo, monkeypatch: pytest.MonkeyPatch, *, pinned_tag: str = "blueprint-v1") -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    repo.write("pyproject.toml", _PY + _SOURCE.format(name="blueprint", tag=pinned_tag))
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write_executable("../bin/uv", _PINNED_ENGINE.format(digest=rendered_header.body_digest(_PINNED_BODY)))
    repo.commit()

    def run_the_stub(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        if "gate" in argv:
            subprocess.run(argv, cwd=cwd, env=upgrade_steps.process_environment(env), check=True, capture_output=True)

    monkeypatch.setattr(upgrade_steps, "run_process", run_the_stub)


def _plan(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def test_after_an_apply_the_plan_does_not_list_what_the_pinned_engine_rendered(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    assert any(".config/blueprint/base.just" in line for line in _plan(repo).drift)
    assert _approve(repo) in {0, 1}
    found = _plan(repo)
    assert found.drift == ()
    assert not found.writes, (found.state, found.writes)


def test_an_apply_that_moves_the_pin_also_leaves_a_plan_with_nothing_to_write(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch, pinned_tag="blueprint-v0")
    planned = _plan(repo)
    assert any("shelf pins to blueprint-v1" in step for step in planned.writes)
    assert status.apply(repo.root, repo.env, planned.digest) in {0, 1}
    found = _plan(repo)
    assert (found.drift, found.writes) == ((), ())


@pytest.mark.parametrize("stale", ["PLC0415", "F401"])
@pytest.mark.parametrize("warning", ["", "warning: Ruff configuration is deprecated"])
def test_an_adopted_repos_pin_upgrade_removes_only_unused_directives(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], stale: str, warning: str
) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)
    repo.env["VIRTUAL_ENV"] = str(repo.root.parent / "engine-build-env")
    repo.write_executable(
        "../bin/uv",
        '#!/bin/sh\n[ "$1 $2 $3 $5" = "run --offline --project ruff" ] || exit 1\n'
        'if [ -n "$VIRTUAL_ENV" ]; then\n'
        "  printf 'warning: `VIRTUAL_ENV=%s` does not match the project environment path `.venv` "
        'and will be ignored\\n\' "$VIRTUAL_ENV" >&2\n'
        "fi\n"
        f"[ -z {shlex.quote(warning)} ] || printf '%s\\n' {shlex.quote(warning)} >&2\n"
        f'shift 5\nexec {shlex.quote(sys.executable)} -m ruff "$@"\n',
    )
    repo.write(
        "pyproject.toml",
        _PY + _SOURCE.format(name="blueprint", tag="blueprint-v1") + '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n',
    )
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    before = f"import os\n\ndef load():\n    import torch  # noqa: {stale}, F401\n    return missing  # noqa: F821, {stale}\n"
    if stale == "F401":
        before = "import os\n\ndef load():\n    return missing  # noqa: F821, F401\n"
    before += f"\nvalue = 1  # noqa: {stale}\n"
    repo.write("src/app.py", before)
    repo.write(
        findings.RECORD,
        json.dumps(
            {
                "ruff:RUF100 src/app.py": 3 if stale == "PLC0415" else 2,
                "ruff:I001 src/app.py": 1,
                "ruff:F401 src/app.py": 1,
                "pyrefly:unknown-name src/app.py": 1,
            }
        ),
    )
    counts = {f"{rule} {path}": n for (rule, path), n in escape_scan.measure(repo.root, None).items()}
    repo.write(".config/escapes.json", json.dumps(counts))
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    tree = _tree(repo.root)
    assert _approve(repo) in {0, 1}
    said = capsys.readouterr()
    if warning:
        assert warning in said.out + said.err
        assert _tree(repo.root) == tree
        return
    assert "does not match the project environment" not in said.out + said.err
    after = (repo.root / "src/app.py").read_text()
    assert after == before.replace(f"{stale}, ", "").replace(f", {stale}", "").replace(f"  # noqa: {stale}\n", "\n")
    held = json.loads((repo.root / ".config/escapes.json").read_text())
    assert held == {f"{rule} {path}": n for (rule, path), n in escape_scan.measure(repo.root, None).items()}
    assert json.loads((repo.root / findings.RECORD).read_text()) == {
        "ruff:I001 src/app.py": 1,
        "ruff:F401 src/app.py": 1,
        "pyrefly:unknown-name src/app.py": 1,
    }


def test_a_second_apply_writes_no_file_and_is_not_refused_for_what_the_first_wrote(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    assert _approve(repo) in {0, 1}
    after_the_first = _tree(repo.root)
    capsys.readouterr()
    assert _approve(repo) in {0, 1}
    seen = capsys.readouterr()
    assert _tree(repo.root) == after_the_first
    assert "nothing to write" in seen.out
    assert "uncommitted changes" not in seen.err


def test_a_pinned_engine_that_cannot_answer_is_said_and_the_running_engine_judges(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    (repo.bin_dir / "uv").write_text("#!/bin/sh\nexit 7\n")
    assert any("base.just" in line for line in _plan(repo).drift)
    assert "pinned blueprint could not judge the render (exit 7)" in capsys.readouterr().err


def test_the_fallback_to_the_running_engine_is_named_in_the_plans_state_line(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    (repo.bin_dir / "uv").write_text("#!/bin/sh\nexit 7\n")
    first = status.text(_plan(repo)).splitlines()[0]
    assert first.startswith("State: ")
    assert "judged by the running engine, not the pinned one: exit 7" in first


def test_a_pinned_engine_that_cannot_answer_prints_its_stderr_and_the_report_exits_non_zero(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    (repo.bin_dir / "uv").write_text("#!/bin/sh\necho 'no such tag blueprint-v0' >&2\nexit 7\n")
    code = status.command(repo.root, repo.env, audit=False, as_json_=False, concern=None, write=False)
    assert code != 0
    assert "no such tag blueprint-v0" in capsys.readouterr().err


def test_a_pinned_engine_that_answers_leaves_the_state_line_plain(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _pin_differs_from_the_running_engine(repo, monkeypatch)
    assert "running engine" not in status.text(_plan(repo)).splitlines()[0]


def test_a_failed_apply_says_what_failed_and_prints_none_of_what_it_had_done(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)

    def dead_index(argv: tuple[str, ...], **_kwargs: object) -> None:
        message = f"{' '.join(argv)}: no route to the index"
        raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", dead_index)
    assert _approve(repo) != 0
    seen = capsys.readouterr()
    assert "every file is back" in seen.err
    assert "no route to the index" in seen.err
    assert "reconciled" not in seen.out + seen.err


def test_a_successful_apply_still_says_what_it_reconciled(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *_args, **_kwargs: None)
    assert _approve(repo) in {0, 1}
    assert f"apply: reconciled legacy part {_PART}" in capsys.readouterr().out
