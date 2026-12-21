"""The `gate.clean-clone` row: a fresh clone runs the gate, its stages, budget, LFS and hostile git config."""

from __future__ import annotations

import itertools
import pathlib
import shutil
import subprocess
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.gate import gate_clone
from blueprint.config import SettingsConfig
from blueprint.model import Context, Profile, Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.model import Finding
    from blueprint.testing import Repo
from packages.blueprint.tests.gate_support import prek_hook, verdict_of


def _recording_tool(repo: Repo, name: str) -> None:
    """A fake tool that appends its arguments to calls.log and succeeds."""
    log = repo.bin_dir / "calls.log"
    (repo.bin_dir / name).write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 0\n')
    (repo.bin_dir / name).chmod(0o755)


def _hostile_git(repo: Repo, tmp_path: Path) -> None:
    """The machine's own git config: every commit signed by a signer that refuses, and global hooks that fail."""
    hooks = tmp_path / "global-hooks"
    hooks.mkdir()
    for hook in ("pre-commit", "post-checkout"):  # a failing post-checkout fails `git clone` itself
        (hooks / hook).write_text("#!/bin/sh\necho 'global hook says no' >&2\nexit 1\n")
        (hooks / hook).chmod(0o755)
    config = tmp_path / "gitconfig"
    config.write_text(f"[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = false\n[core]\n\thooksPath = {hooks}\n")
    repo.env["GIT_CONFIG_GLOBAL"] = str(config)


def _lfs_gate_repo(repo: Repo, lfs_script: str | None) -> None:
    if lfs_script is not None:
        (repo.bin_dir / "git-lfs").write_text(lfs_script)
        (repo.bin_dir / "git-lfs").chmod(0o755)
    repo.write(".gitattributes", "*.bin filter=lfs diff=lfs merge=lfs -text\n")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.write("justfile", "check:\n\ttrue\n")
    repo.commit()


def _runaway_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """A clock that counts a second a call, so a real sub-second gate reads as over any budget."""
    ticks = itertools.count(step=1000)
    monkeypatch.setattr(gate_clone, "time", SimpleNamespace(monotonic=lambda: float(next(ticks))))


def test_a_hooks_path_fails_because_a_fresh_clone_runs_nothing(repo: Repo) -> None:
    prek_hook(repo)
    repo.git("config", "core.hooksPath", str(repo.root / ".beads/hooks"))
    verdict, evidence = verdict_of(repo, "gate.hooks-installed")
    assert verdict is Verdict.FAILING
    assert "fresh clone" in evidence


def test_clean_clone_is_audit_only_and_left_out_of_the_gate_run(repo: Repo) -> None:
    rows = run(repo.root, concern="gate", env=repo.env).rows
    assert "gate.clean-clone" not in {r.id for r in rows}


def test_clean_clone_passes_within_its_budget(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING


@pytest.mark.parametrize(
    ("failed", "timed_out", "budget", "lfs", "verdict", "prefix"),
    [
        ("", False, 1204, True, Verdict.PASSING, "fresh-clone gate passed in 207s (budget 1204s)"),
        ("", False, 1204, False, Verdict.PASSING, "fresh-clone gate passed in 207s (budget 1204s)"),
        ("", False, 60, True, Verdict.FAILING, "fresh-clone gate took 207s, budget 60s"),
        ("", False, None, False, Verdict.NOT_SET_UP, "fresh-clone gate passed in 207s; no budget recorded"),
        ("clone", False, 1204, True, Verdict.NOT_CHECKED, "could not clone the repository"),
        ("lfs", False, 1204, True, Verdict.NOT_CHECKED, "the repo uses LFS and `git lfs pull` in the fresh clone failed:"),
        ("mise trust", False, 1204, True, Verdict.FAILING, "fresh-clone step `mise trust --yes .` failed:"),
        ("mise install", False, 1204, True, Verdict.FAILING, "fresh-clone step `mise install --locked` failed:"),
        ("uv sync", True, 1204, True, Verdict.NOT_CHECKED, "fresh-clone step `uv sync --locked` timed out after 600s"),
        ("bd bootstrap", False, 1204, True, Verdict.FAILING, "fresh-clone step `bd bootstrap --yes` failed:"),
        ("gate", False, 1204, True, Verdict.FAILING, "`just check` step lint fails in a fresh clone (207s):"),
        ("gate", True, 1204, True, Verdict.NOT_CHECKED, "`just check` in a fresh clone timed out after 3600s"),
    ],
)
def test_clean_clone_reports_ordered_stage_timings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    failed: str,
    timed_out: bool,
    budget: int | None,
    lfs: bool,
    verdict: Verdict,
    prefix: str,
) -> None:
    # shelf-nbmm.30: a long bootstrap or failed gate must identify where the clone spent its budget.
    ctx = Context(tmp_path, Profile("", (), (), (), None), env={"HOME": str(tmp_path)}, settings=SettingsConfig(clean_clone_seconds=budget))
    if lfs:
        (tmp_path / ".gitattributes").write_text("*.bin filter=lfs\n")
    clock = [0.0]
    ran: list[str] = []
    durations = {"clone": 2, "lfs": 3, "mise trust": 1, "mise install": 40, "uv sync": 12, "bd bootstrap": 4, "gate": 150}

    def run_stage(
        self: Context, *argv: str, timeout: float = 120, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str] | None:
        if argv == ("git", "lfs", "version"):
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv == ("uptime",):
            return subprocess.CompletedProcess(argv, 0, "load averages: 2.31 2.05 1.90", "")
        stage = (
            "clone"
            if "clone" in argv
            else "lfs"
            if argv[:3] == ("git", "lfs", "pull")
            else "gate"
            if argv[-1] == "check"
            else " ".join(argv[:2])
        )
        ran.append(stage)
        clock[0] += durations[stage]
        if stage == "clone":
            folder = tmp_path / argv[-1]
            for marker in ("mise.toml", "uv.lock", ".beads/config.yaml"):
                path = folder / marker
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        if stage == failed and timed_out:
            self.timeouts.append((argv, timeout))  # what the real run_fresh records when the child outlives its limit
            return None
        return subprocess.CompletedProcess(argv, int(stage == failed), "gate: failed: lint\n--- lint\ninvalid syntax\n", "")

    monkeypatch.setattr(Context, "run", run_stage)
    monkeypatch.setattr(Context, "run_fresh", run_stage)
    monkeypatch.setattr(Context, "git", lambda self, *argv: "HEAD" if argv == ("rev-parse", "HEAD") else "")
    monkeypatch.setattr(gate_clone, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    finding = gate_clone.clean_clone(ctx)
    assert finding.verdict is verdict
    assert finding.evidence.startswith(prefix)
    # Retries belong to the same bootstrap stage; stages that never started are absent.
    ordered = [stage for stage in durations if lfs or stage != "lfs"]
    if failed:
        ordered = ordered[: ordered.index(failed) + 1]
    assert list(dict.fromkeys(ran)) == ordered
    expected = ", ".join(f"{stage} {durations[stage] * ran.count(stage)}s" for stage in ordered)
    assert finding.evidence.endswith(f"; HEAD clone stages: {expected}")
    assert capsys.readouterr().err.splitlines() == [
        f"stage {'check' if stage == 'gate' else stage}: {'fail' if stage == failed else 'pass'} {durations[stage] * ran.count(stage)}s"
        for stage in ordered
    ]


@pytest.mark.parametrize("clone_seconds", [2, 3000])
def test_clean_clone_budget_excludes_clone_and_lfs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clone_seconds: int) -> None:
    # shelf-nbmm.30: slow cloning and LFS are evidence, without changing recorded budget semantics.
    ctx = Context(tmp_path, Profile("", (), (), (), None), env={"HOME": str(tmp_path)}, settings=SettingsConfig(clean_clone_seconds=7))
    (tmp_path / ".gitattributes").write_text("*.bin filter=lfs\n")
    clock = [0.0]

    def run_stage(
        self: Context, *argv: str, timeout: float = 120, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        if "clone" in argv:
            clock[0] += clone_seconds
        elif argv[:3] == ("git", "lfs", "pull"):
            clock[0] += 900
        elif argv[-1] == "check":
            clock[0] += 7
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(Context, "run", run_stage)
    monkeypatch.setattr(Context, "run_fresh", run_stage)
    monkeypatch.setattr(Context, "git", lambda self, *argv: "HEAD" if argv == ("rev-parse", "HEAD") else "")
    monkeypatch.setattr(gate_clone, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    finding = gate_clone.clean_clone(ctx)
    assert finding.verdict is Verdict.PASSING
    assert finding.evidence == f"fresh-clone gate passed in 7s (budget 7s); HEAD clone stages: clone {clone_seconds}s, lfs 900s, gate 7s"


def test_clean_clone_over_budget_reports_this_machines_load_average(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _runaway_clock(monkeypatch)
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.fake_tool(repo.bin_dir / "uptime", " 12:00  up 2 days, 1 user, load averages: 2.31 2.05 1.90")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "budget 60s" in evidence
    assert "2.31" in evidence


def test_clean_clone_over_budget_without_a_load_reading_still_fails_and_says_so(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _runaway_clock(monkeypatch)
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    (repo.bin_dir / "uptime").write_text("#!/bin/sh\nexit 1\n")
    (repo.bin_dir / "uptime").chmod(0o755)
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "budget 60s" in evidence
    assert "load average unavailable" in evidence


def test_clean_clone_never_passes_on_an_uncommitted_file_and_names_it(repo: Repo) -> None:
    # HEAD fails, the working tree passes: the row says what to commit (a consumer, shelf-83g), and never passes on it.
    repo.write("justfile", "check:\n\ttest -f generated.txt\n")
    repo.commit()
    repo.write("generated.txt", "only on this machine")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.NOT_CHECKED
    assert "commit to verify" in evidence
    assert "generated.txt" in evidence


def test_clean_clone_still_fails_when_the_working_tree_fails_too(repo: Repo) -> None:
    repo.write("justfile", "check:\n\tfalse\n")
    repo.commit()
    repo.write("notes.txt", "x")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "second pass, a different tree (working tree snapshot" in evidence  # the second pass is told when it fails too
    assert "working tree snapshot stages:" in evidence


def test_clean_clone_evidence_is_the_cause_not_the_runners_own_trailer(repo: Repo) -> None:
    # a consumer: the runner's "recipe `check` failed" trailer said nothing; the cause was the line printed before it.
    repo.write("justfile", "check:\n\t@echo 'cannot read missing-config.toml' >&2\n\t@exit 3\n")
    repo.commit()
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "missing-config.toml" in evidence
    assert "recipe `check` failed" not in evidence


def test_clean_clone_evidence_names_the_command_that_failed(repo: Repo) -> None:
    repo.write("justfile", "check:\n\t@echo compiling\n\t@echo 'lint: 3 errors' >&2; exit 1\n")
    repo.commit()
    assert "lint: 3 errors" in verdict_of(repo, "gate.clean-clone", audit=True)[1]


def test_clean_clone_runs_the_fresh_clone_steps_before_the_gate(repo: Repo) -> None:
    # a consumer (shelf-45k, shelf-8q7): an untrusted mise.toml and a clone with no bd database failed every fresh clone.
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("mise.toml", '[tools]\nprek = "0.5.5"\n')
    repo.write(".beads/config.yaml", "")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    _recording_tool(repo, "mise")
    _recording_tool(repo, "bd")
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    calls = (repo.bin_dir / "calls.log").read_text().splitlines()
    assert calls[:3] == ["mise trust --yes .", "mise install --locked", "bd bootstrap --yes"]


def test_clean_clone_installs_the_node_packages_the_way_the_repo_does_before_the_gate(repo: Repo) -> None:
    # a consumer: the fresh snapshot had no `pnpm install`, so a node module's steps failed on missing packages.
    repo.write("justfile", "check:\n\ttest -f calls.log || true\n")
    repo.write("ui/pnpm-lock.yaml", "lock\n")
    repo.write(".config/blueprint.toml", '[settings]\nclean-clone-seconds = 60\n\n[[module]]\npath = "ui"\nstack = "node"\n')
    repo.commit()
    log = repo.bin_dir / "calls.log"
    (repo.bin_dir / "pnpm").write_text(f'#!/bin/sh\necho "pnpm $* in ${{PWD##*/}}" >> "{log}"\nexit 0\n')
    (repo.bin_dir / "pnpm").chmod(0o755)
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    assert log.read_text().splitlines() == ["pnpm install --frozen-lockfile in ui"]


def test_clean_clone_names_a_node_install_that_failed(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("ui/pnpm-lock.yaml", "lock\n")
    repo.write(".config/blueprint.toml", '[[module]]\npath = "ui"\nstack = "node"\n')
    repo.commit()
    (repo.bin_dir / "pnpm").write_text("#!/bin/sh\necho 'ERR_PNPM_OUTDATED_LOCKFILE' >&2\nexit 1\n")
    (repo.bin_dir / "pnpm").chmod(0o755)
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "pnpm install --frozen-lockfile" in evidence
    assert "ERR_PNPM_OUTDATED_LOCKFILE" in evidence


def test_clean_clone_trusts_only_its_own_throwaway_clone_never_the_owners_checkout(repo: Repo) -> None:
    # shelf-nbmm.3: `mise trust` here trusts committed content copied to a temp dir; the owner's real checkout stays untrusted.
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("mise.toml", '[tools]\nprek = "0.5.5"\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    seen = repo.bin_dir / "trust-cwd.log"
    (repo.bin_dir / "mise").write_text(f'#!/bin/sh\n[ "$1" = trust ] && pwd -P >> "{seen}"\nexit 0\n')
    (repo.bin_dir / "mise").chmod(0o755)
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    trusted = [pathlib.Path(line).resolve() for line in seen.read_text().splitlines()]
    assert len(trusted) == 1
    assert trusted[0] != repo.root.resolve()
    assert trusted[0].name.startswith("blueprint-clone-")


def test_clean_clone_ignores_the_injected_homes_and_the_system_mise_config(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("mise.toml", '[tools]\nprek = "0.5.5"\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    seen = repo.bin_dir / "seen.log"
    (repo.bin_dir / "mise").write_text(f'#!/bin/sh\necho "$MISE_IGNORED_CONFIG_PATHS $MISE_SYSTEM_CONFIG_FILE" >> "{seen}"\nexit 0\n')
    (repo.bin_dir / "mise").chmod(0o755)
    repo.env["HOME"] = "/injected/home"
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    assert set(seen.read_text().split()) == {"/injected/home/.config/mise", "/nonexistent/mise/config.toml"}


def test_clean_clone_names_a_fresh_clone_step_that_failed(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".beads/config.yaml", "")
    repo.commit()
    repo.fake_tool(repo.bin_dir / "bd", "Error: no remote")
    (repo.bin_dir / "bd").write_text("#!/bin/sh\necho 'Error: no remote' >&2\nexit 1\n")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "bd bootstrap" in evidence


def test_clean_clone_retries_bd_bootstrap_over_the_other_transport(repo: Repo) -> None:
    # a consumer: its committed remote is https, the devbox has only an SSH key; CI is the reverse.
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".beads/config.yaml", "")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    (repo.bin_dir / "bd").write_text('#!/bin/sh\n[ -n "$GIT_CONFIG_COUNT" ] && exit 0\necho "Error: auth" >&2; exit 1\n')
    (repo.bin_dir / "bd").chmod(0o755)
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING


def test_clean_clone_does_not_count_a_dirty_submodule_as_uncommitted(repo: Repo, tmp_path: Path) -> None:
    # a consumer: Unity's import rewrote materials inside a licensed submodule; that is not this repo's uncommitted work.
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=vendor, check=True)
    (vendor / "mat.txt").write_text("a")
    subprocess.run(["git", "add", "."], cwd=vendor, check=True)
    subprocess.run(["git", "commit", "-qm", "v"], cwd=vendor, check=True)
    repo.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(vendor), "third_party/uma")
    repo.write("justfile", "check:\n\ttest -f generated.txt\n")
    repo.commit()
    repo.write("third_party/uma/mat.txt", "rewritten by the import")
    repo.write("generated.txt", "only on this machine")
    evidence = verdict_of(repo, "gate.clean-clone", audit=True)[1]
    assert "generated.txt" in evidence
    assert "third_party/uma" not in evidence


def test_clean_clone_is_not_failed_by_an_lfs_smudge_filter(repo: Repo, tmp_path: Path) -> None:
    # a consumer: git ran the git-lfs shim as the smudge filter during clone and it errored; the clone skips smudge.
    repo.fake_tool(repo.bin_dir / "git-lfs", "")
    (repo.bin_dir / "git-lfs").write_text(
        '#!/bin/sh\n[ "$1" = pull ] || [ "$1" = version ] && exit 0\n[ -n "$GIT_LFS_SKIP_SMUDGE" ] && cat && exit 0\nexit 1\n'
    )
    config = tmp_path / "gitconfig"
    config.write_text('[filter "lfs"]\n\tsmudge = git-lfs smudge -- %f\n\trequired = true\n')
    repo.env |= {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}
    repo.write(".gitattributes", "*.bin filter=lfs\n")
    repo.write("a.bin", "x")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.write("justfile", "check:\n\ttrue\n")
    repo.git("-c", "filter.lfs.clean=cat", "add", "-A")
    repo.git("-c", "filter.lfs.clean=cat", "commit", "-qm", "x")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.PASSING, evidence


def test_clean_clone_pulls_lfs_files_in_the_clone_before_the_gate(repo: Repo, tmp_path: Path) -> None:
    log = tmp_path / "pulled.txt"
    _lfs_gate_repo(repo, f'#!/bin/sh\necho "$@ skip=$GIT_LFS_SKIP_SMUDGE cwd=$PWD" >> {log}\nexit 0\n')
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    assert "pull skip=1" in log.read_text()
    assert "blueprint-clone-" in log.read_text()


def test_clean_clone_is_not_checked_when_the_lfs_pull_fails(repo: Repo) -> None:
    _lfs_gate_repo(repo, "#!/bin/sh\n[ \"$1\" = pull ] && { echo 'batch response: 404' >&2; exit 2; }\nexit 0\n")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.NOT_CHECKED
    assert "git lfs pull" in evidence


def test_clean_clone_is_not_checked_when_an_lfs_repo_has_no_git_lfs(repo: Repo, tmp_path: Path) -> None:
    _lfs_gate_repo(repo, None)
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git") or "git")
    (only_git / "make").symlink_to(shutil.which("make") or "make")
    repo.env["PATH"] = str(only_git)
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.NOT_CHECKED
    assert "git-lfs is not installed" in evidence


def test_clean_clone_names_the_failing_step_and_shows_its_log(repo: Repo) -> None:
    repo.write(
        "justfile",
        "check:\n"
        "    @echo '--- lint'\n"
        + "".join(f"    @echo 'line {n}'\n" for n in range(1, 31))
        + "    @echo 'gate: lint 1s ✗ -- total 1s'\n    @echo 'gate: failed: lint'\n    @exit 1\n",
    )
    repo.commit()
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "step lint" in evidence
    assert "--- lint" in evidence
    assert "line 1\n" in evidence
    assert "line 20" in evidence
    assert "line 21" not in evidence


def test_a_failing_clean_clone_is_not_mixed_with_unmerged_branches(repo: Repo) -> None:
    repo.write("justfile", "check:\n    @exit 1\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("justfile", "check:\n    @true\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/feature", "HEAD")
    repo.git("checkout", "-q", "main")
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    assert "unmerged remote branch" not in evidence


def test_clean_clone_snapshot_survives_commit_signing_and_global_hooks(repo: Repo, tmp_path: Path) -> None:
    # The snapshot is a throwaway one-commit repo: the owner's signing key or global hooks must not lose the "commit to verify".
    repo.write("justfile", "check:\n\ttest -f generated.txt\n")
    repo.commit()
    repo.write("generated.txt", "only on this machine")
    _hostile_git(repo, tmp_path)
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.NOT_CHECKED
    assert "commit to verify" in evidence


def test_clean_clone_never_hands_the_clone_another_checkouts_bd_database(repo: Repo) -> None:
    # BEADS_DIR (or any BD_*) from the shell points bd at another checkout's database: the clone must bootstrap its own.
    repo.write("justfile", "check:\n\tenv | grep -E '^(BD|BEADS)_' | sort >> \"$SEEN\" || true\n")
    repo.write(".beads/config.yaml", "")
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    seen = repo.bin_dir / "seen.log"
    (repo.bin_dir / "bd").write_text(f"#!/bin/sh\nenv | grep -E '^(BD|BEADS)_' | sort >> \"{seen}\"\nexit 0\n")
    (repo.bin_dir / "bd").chmod(0o755)
    repo.env.update({"BEADS_DIR": "/elsewhere/.beads", "BD_ACTOR": "someone", "BEADS_DB": "/elsewhere/db", "SEEN": str(seen)})
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    assert set(seen.read_text().split()) == {"BD_DISABLE_METRICS=1"}


def test_clean_clone_judges_the_repo_not_the_machine(repo: Repo, tmp_path: Path) -> None:
    # Every trap of a real workstation at once (NixOS + an owner's dotfiles + another checkout's shell): signed commits, failing
    # global hooks, BEADS_DIR and BD_* in the env, a HOME whose mise config pins `latest`. The verdict must be the repo's own.
    repo.write("justfile", "check:\n\ttest -f generated.txt\n")
    repo.write("mise.toml", '[tools]\nprek = "0.6.1"\n')
    repo.write(".beads/config.yaml", "")
    repo.commit()
    repo.write("generated.txt", "only on this machine")
    _hostile_git(repo, tmp_path)
    seen = repo.bin_dir / "seen.log"
    for tool in ("bd", "mise"):
        (repo.bin_dir / tool).write_text(
            f'#!/bin/sh\necho "{tool} $MISE_IGNORED_CONFIG_PATHS $MISE_SYSTEM_CONFIG_FILE $(env | grep -cE \'^(BD|BEADS)_\')" >> "{seen}"\n'
        )
        (repo.bin_dir / tool).chmod(0o755)
    home = tmp_path / "home"
    (home / ".config/mise").mkdir(parents=True)
    (home / ".config/mise/config.toml").write_text('[tools]\nnode = "latest"\n')
    repo.env.update({"HOME": str(home), "BEADS_DIR": "/elsewhere/.beads", "BD_ACTOR": "someone"})
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.NOT_CHECKED, evidence
    assert "commit to verify" in evidence
    calls = seen.read_text().splitlines()
    assert {line.split()[0] for line in calls} == {"bd", "mise"}
    assert all(line.split()[1:] == [f"{home}/.config/mise", "/nonexistent/mise/config.toml", "1"] for line in calls), calls


def test_an_over_budget_clone_names_the_setting_and_twice_the_run(tmp_path: Path) -> None:
    """2026-12-15: a stale 120 s budget on an 8-minute gate stayed a warning for days; the row names the setting and a value."""
    done = subprocess.CompletedProcess((), 0, "", "")
    ctx = Context(tmp_path, Profile("", (), (), (), None), env={}, settings=SettingsConfig(clean_clone_seconds=60))
    finding = gate_clone._judge_clone(done, 207, 60, ctx)
    assert finding.verdict is Verdict.FAILING
    assert "`clean-clone-seconds`" in finding.remediation
    assert "`414`" in finding.remediation


def _judged(out: str, took: int, budget: int) -> Finding:
    done = subprocess.CompletedProcess(("just", "check"), 0, out, "")
    return gate_clone._judge_clone(done, took, budget, Context(pathlib.Path(), Profile("", (), (), (), None)))


def test_the_queue_wait_is_reported_and_not_charged_to_the_budget() -> None:
    # shelf-nbmm.127: 536 s measured, most of it waiting behind other sessions' gates.
    found = _judged("gate: got the gate slot after 400.4s\ngate test: got a heavy slot after 80s\n", 536, 100)
    assert found.verdict is Verdict.PASSING
    assert found.evidence == "fresh-clone gate passed in 536s, of which queued 480s (budget 100s, queue excluded)"


def test_a_queue_free_run_reads_as_before() -> None:
    assert _judged("", 90, 100).evidence == "fresh-clone gate passed in 90s (budget 100s)"


def test_a_run_over_budget_after_the_queue_still_fails() -> None:
    found = _judged("gate: got the gate slot after 10s\n", 300, 100)
    assert found.verdict is Verdict.FAILING
    assert "took 300s, of which queued 10s, budget 100s (queue excluded)" in found.evidence


def test_receipt_skipped_steps_name_the_run_warm() -> None:
    found = _judged("gate lint: skipped (receipt)\ngate test: skipped (receipt)\ngate arch: pass\n", 30, 100)
    assert found.evidence.endswith("; warm: 2 step(s) skipped by receipts, not a cold baseline")


def _passes_by_tree(repo: Repo) -> list[str]:
    """Each `just check` the row ran, as the tree it ran in: `head` (no generated.txt) or `working` (the uncommitted file)."""
    repo.write("justfile", 'check:\n\ttest -f generated.txt && echo working >> "$SEEN" || { echo head >> "$SEEN"; exit 1; }\n')
    repo.commit()
    repo.write("generated.txt", "only on this machine")
    seen = repo.bin_dir / "passes.log"
    repo.env["SEEN"] = str(seen)
    verdict_of(repo, "gate.clean-clone", audit=True)
    return seen.read_text().split()


def test_clean_clone_checks_each_distinct_tree_once(repo: Repo) -> None:
    # Two passes, two trees: committed HEAD, then the working tree with the uncommitted writes. Neither is redundant.
    assert _passes_by_tree(repo) == ["head", "working"]


def test_clean_clone_names_both_passes_why_and_their_seconds(repo: Repo) -> None:
    _passes_by_tree(repo)
    _, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert "HEAD clone stages:" in evidence
    assert "working tree snapshot stages:" in evidence
    assert "different tree" in evidence
    assert "gate " in evidence.split("working tree snapshot stages:")[1]


def test_clean_clone_runs_one_pass_when_head_passes(repo: Repo) -> None:
    repo.write("justfile", 'check:\n\techo run >> "$SEEN"\n')
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-seconds = 60\n")
    repo.commit()
    repo.write("notes.txt", "uncommitted")
    seen = repo.bin_dir / "passes.log"
    repo.env["SEEN"] = str(seen)
    assert verdict_of(repo, "gate.clean-clone", audit=True)[0] is Verdict.PASSING
    assert seen.read_text().split() == ["run"]


def test_clean_clone_says_on_stderr_why_a_second_pass_starts(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _passes_by_tree(repo)
    err = capsys.readouterr().err
    assert "second pass on the working tree snapshot: the HEAD clone failed" in err
    assert "files are uncommitted" in err
    assert err.index("second pass") < err.index("stage working tree snapshot check")
