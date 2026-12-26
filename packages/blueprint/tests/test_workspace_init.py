from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render, workspace_init
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
{body}
"""
_TOOLS = {
    "mise": """case "$1" in
    trust) if [ -f "$STUB_TRUSTED" ]; then echo "$PWD: trusted"; else echo "$PWD: untrusted"; fi ;;
    install) [ -f "$STUB_TRUSTED" ] || exit 1; touch "$STUB_INSTALLED" ;;
esac""",
    "uv": '[ -f "$STUB_INSTALLED" ] || exit 1',
    "pnpm": """[ -f "$STUB_INSTALLED" ] || exit 1
echo "pnpm in ${PWD##*/}" >> "$STUB_LOG"
""",
    "prek": """[ -f "$STUB_INSTALLED" ] || exit 1
mkdir -p "$(git rev-parse --git-path hooks)"
: > "$(git rev-parse --git-path hooks/pre-commit)"
""",
    "bd": """case "$1" in
    bootstrap) [ -f "$STUB_INSTALLED" ] || exit 1; [ "$(stat -f %Lp .beads 2>/dev/null || stat -c %a .beads)" = 700 ] || exit 1
        mkdir -p .beads/embeddeddolt ;;
    list) [ -d .beads/embeddeddolt ] || exit 1; echo "$STUB_BEADS" ;;
esac""",
}


_APPENDS = """printf '\\nsync:\\n    remote: "https://example.invalid/o/r.git"\\n' >> .beads/config.yaml"""


class Workspace:
    def __init__(self, repo: Repo) -> None:
        self.repo = repo
        self.log = repo.root.parent / "stub.log"
        self.log.write_text("")
        for name, body in _TOOLS.items():
            tool = repo.bin_dir / name
            tool.write_text(_STUB.format(body=body), encoding="utf-8")
            tool.chmod(0o755)
        self.trusted = repo.root.parent / "trusted"
        self.installed = repo.root.parent / "installed"
        repo.env.update(
            STUB_LOG=str(self.log), STUB_TRUSTED=str(self.trusted), STUB_INSTALLED=str(self.installed), STUB_BEADS='[{"id": "x-1"}]'
        )
        self.trusted.touch()
        repo.write(".config/mise.toml", '[tools]\nuv = "1"\n')
        repo.write(".config/mise.lock", "lock\n")
        repo.write("uv.lock", "lock\n")
        repo.write(".beads/config.yaml", "sync:\n")
        repo.write(".config/pre-commit-config.yaml", "repos: []\n")
        repo.write(workspace_init.PATH, workspace_init.render("."))
        (repo.root / ".beads").chmod(0o755)

    def init(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        folder = cwd or self.repo.root
        return subprocess.run(
            ["/bin/sh", str(folder / workspace_init.PATH), *args],
            cwd=folder,
            env=self.repo.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()


@pytest.fixture
def ws(repo: Repo) -> Workspace:
    return Workspace(repo)


def test_a_fresh_workspace_is_made_ready_in_order_with_timed_stages(ws: Workspace) -> None:
    done = ws.init()
    assert done.returncode == 0, done.stderr
    assert [c.split()[0] + " " + c.split()[1] for c in ws.calls() if not c.startswith("mise trust")] == [
        "mise install",
        "uv sync",
        "bd bootstrap",
        "bd list",
        "prek install",
    ]
    for stage in ("mise install", "uv sync", "bd bootstrap", "prek install"):
        assert f"workspace-init: {stage} ok " in done.stderr
    assert oct((ws.repo.root / ".beads").stat().st_mode & 0o777) == "0o700"


def test_a_node_folder_with_a_lockfile_gets_its_frozen_install_after_the_stack_sync(ws: Workspace) -> None:
    ws.repo.write("ui/pnpm-lock.yaml", "lock\n")
    ws.repo.write(workspace_init.PATH, workspace_init.render(".", ("ui",)))
    done = ws.init()
    assert done.returncode == 0, done.stderr
    calls = ws.calls()
    assert "pnpm install --frozen-lockfile" in calls
    assert calls.index("pnpm in ui") == calls.index("pnpm install --frozen-lockfile") + 1
    assert calls.index("uv sync --locked") < calls.index("pnpm install --frozen-lockfile")
    assert "workspace-init: pnpm install ui ok " in done.stderr
    ws.repo.write("ui/pnpm-lock.yaml", "newer\n")
    before = len(ws.calls())
    assert ws.init().returncode == 0
    assert len(ws.calls()) > before


def test_the_init_waits_for_an_install_already_running_and_reuses_it(ws: Workspace) -> None:
    ws.repo.write("ui/pnpm-lock.yaml", "lock\n")
    ws.repo.write(workspace_init.PATH, workspace_init.render(".", ("ui",)))
    assert ws.init().returncode == 0
    assert ws.init("--force").returncode == 0
    assert ws.calls().count("pnpm install --frozen-lockfile") == 2
    lock = ws.repo.root / "ui" / ".node-install.lock"
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))
    (ws.repo.root / "ui" / "node_modules" / ".blueprint-install").unlink()
    ws.repo.env.update(BLUEPRINT_INSTALL_WAIT="1")
    ws.repo.write("uv.lock", "newer lock\n")
    done = ws.init()
    assert done.returncode == 1
    assert str(os.getpid()) in done.stderr
    assert ws.calls().count("pnpm install --frozen-lockfile") == 2


@pytest.mark.parametrize("status", [0, 1])
def test_the_line_bootstrap_appends_does_not_stay_in_the_tree(ws: Workspace, status: int) -> None:
    bootstrap = f"mkdir -p .beads/embeddeddolt; {_APPENDS}; exit {status} ;;"
    (ws.repo.bin_dir / "bd").write_text(
        _STUB.format(body=_TOOLS["bd"].replace("mkdir -p .beads/embeddeddolt ;;", bootstrap)),
        encoding="utf-8",
    )
    ws.repo.write(".gitignore", ".beads/embeddeddolt\n")
    ws.repo.write(".beads/config.yaml", "no-git-ops: true\n")
    ws.repo.git("add", "-A")
    ws.repo.git("commit", "-qm", "init")
    done = ws.init()
    assert done.returncode == status, done.stderr
    assert ws.repo.git("status", "--porcelain").strip() == ""


def test_a_node_folder_without_a_lockfile_is_left_alone(ws: Workspace) -> None:
    ws.repo.write(workspace_init.PATH, workspace_init.render(".", ("ui",)))
    assert ws.init().returncode == 0
    assert not any(c.startswith("pnpm") for c in ws.calls())


def test_the_rendered_script_names_the_declared_node_folders(repo: Repo) -> None:
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".config/blueprint.toml", '[[module]]\npath = "ui"\nstack = "node"\n')
    repo.write("ui/pnpm-lock.yaml", "lock\n")
    assert render.parts(repo.root)[workspace_init.PATH] == workspace_init.render(".", ("ui",))


def test_a_second_run_changes_nothing_and_a_changed_lock_runs_again(ws: Workspace) -> None:
    assert ws.init().returncode == 0
    before = ws.calls()
    again = ws.init()
    assert again.returncode == 0
    assert again.stderr == ""
    assert ws.calls() == before
    ws.repo.write("uv.lock", "newer lock\n")
    assert ws.init().returncode == 0
    assert len(ws.calls()) > len(before)


def test_force_runs_every_stage_again(ws: Workspace) -> None:
    assert ws.init().returncode == 0
    before = len(ws.calls())
    assert ws.init("--force").returncode == 0
    assert len(ws.calls()) > before


def test_an_untrusted_config_is_diagnosed_before_any_change_and_never_trusted(repo: Repo) -> None:
    ws = Workspace(repo)
    ws.trusted.unlink()
    done = ws.init()
    assert done.returncode == 3
    assert "mise config is untrusted" in done.stderr
    assert "mise trust --yes .config/mise.toml" in done.stderr
    assert "Nothing was changed" in done.stderr
    assert all(call.startswith("mise trust --show") for call in ws.calls())
    assert not ws.installed.exists()
    assert not (repo.root / ".beads" / "embeddeddolt").exists()
    assert oct((repo.root / ".beads").stat().st_mode & 0o777) == "0o755"


def test_a_failing_stage_names_itself_and_stops(ws: Workspace) -> None:
    (ws.repo.bin_dir / "uv").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    done = ws.init()
    assert done.returncode == 1
    assert "workspace-init: uv sync FAILED" in done.stderr
    assert not any(call.startswith("bd bootstrap") for call in ws.calls())


def test_an_empty_database_after_bootstrap_is_warned_about(ws: Workspace) -> None:
    ws.repo.env["STUB_BEADS"] = "[]"
    done = ws.init()
    assert done.returncode == 0
    assert "holds no bead after bootstrap" in done.stderr


def test_a_linked_worktree_gets_its_own_marker_and_runs_without_a_manual_step(ws: Workspace) -> None:
    ws.repo.write(".gitignore", ".beads/embeddeddolt\n")
    ws.repo.git("add", "-A")
    ws.repo.git("commit", "-qm", "init")
    assert ws.init().returncode == 0
    sibling = ws.repo.root.parent / "sibling"
    ws.repo.git("worktree", "add", "-q", str(sibling), "-b", "other")
    before = len(ws.calls())
    done = ws.init(cwd=sibling)
    assert done.returncode == 0, done.stderr
    assert any(call.startswith("bd bootstrap") for call in ws.calls()[before:])
    assert (sibling / ".beads" / "embeddeddolt").is_dir()


def test_the_dolt_remote_info_branch_is_excluded_from_every_fetch(ws: Workspace) -> None:
    ws.repo.write(".gitignore", ".beads/embeddeddolt\n")
    ws.repo.git("add", "-A")
    ws.repo.git("commit", "-qm", "init")
    remote = ws.repo.root.parent / "remote.git"
    ws.repo.git("clone", "-q", "--bare", ".", str(remote))
    ws.repo.git("branch", "__dolt_remote_info__", "HEAD")
    ws.repo.git("push", "-q", str(remote), "__dolt_remote_info__")
    ws.repo.git("remote", "add", "origin", str(remote))
    assert ws.init().returncode == 0
    assert ws.init("--force").returncode == 0
    assert "refs/heads/__dolt_remote_info__" in ws.repo.git("ls-remote", "origin")
    refspecs = ws.repo.git("config", "--get-all", "remote.origin.fetch").split()
    assert refspecs == ["+refs/heads/*:refs/remotes/origin/*", "^refs/heads/__dolt_remote_info__"]
    ws.repo.git("fetch", "-q", "origin")
    heads = ws.repo.git("for-each-ref", "--format=%(refname)", "refs/remotes/origin")
    assert "__dolt_remote_info__" not in heads
    assert "refs/remotes/origin/" in heads


def test_help_changes_nothing_and_an_unknown_flag_is_refused(ws: Workspace) -> None:
    helped = ws.init("--help")
    assert helped.returncode == 0
    assert "Usage:" in helped.stdout
    assert ws.calls() == []
    assert ws.init("--nope").returncode == 2


def test_the_script_is_rendered_where_the_repo_has_something_to_initialise(repo: Repo) -> None:
    assert workspace_init.PATH not in render.parts(repo.root)
    repo.write(".config/mise.toml", "[tools]\n")
    assert render.parts(repo.root)[workspace_init.PATH] == workspace_init.render(".")


def _hooks(command: str) -> str:
    return json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": command}]}]}})


@pytest.mark.parametrize(
    ("settings", "verdict"),
    [
        (None, Verdict.NOT_SET_UP),
        (_hooks("bd prime --hook-json"), Verdict.NOT_SET_UP),
        (_hooks(workspace_init.HOOK_COMMAND), Verdict.PASSING),
    ],
)
def test_session_start_runs_the_workspace_init(repo: Repo, settings: str | None, verdict: Verdict) -> None:
    repo.write(".config/mise.toml", "[tools]\n")
    if settings:
        repo.write(".claude/settings.json", settings)
    rows = {r.id: r.verdict for r in run(repo.root, concern="agents", env=repo.env).rows}
    assert rows["agents.workspace-init-hook"] is verdict


def test_a_repo_with_nothing_to_initialise_is_not_asked_for_the_hook(repo: Repo) -> None:
    rows = {r.id: r.verdict for r in run(repo.root, concern="agents", env=repo.env).rows}
    assert rows["agents.workspace-init-hook"] is Verdict.NOT_APPLICABLE


def test_the_rendered_script_is_posix_sh_and_documents_its_exits() -> None:
    text = workspace_init.render(".")
    assert text.startswith("#!/bin/sh\n")
    assert "@UV_FOLDER@" not in text


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck is not installed")
def test_the_rendered_script_passes_shellcheck_with_the_node_install_in_it(tmp_path: Path) -> None:
    script = tmp_path / "workspace-init"
    script.write_text(workspace_init.render("backend", ["frontend"]), encoding="utf-8")
    done = subprocess.run(["shellcheck", str(script)], capture_output=True, text=True, check=False)
    assert done.stdout == ""
