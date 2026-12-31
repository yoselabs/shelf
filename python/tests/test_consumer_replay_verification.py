from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.gate import gate_clone
from blueprint.model import Context, Profile
from blueprint.tally import Row, Run

from blueprint import verification
from tests.consumer_replay_fixtures import isolate_replay_scratch
from tests.test_consumer_replay import commands, consumers, fake_shelf, run_git
from tests.test_consumer_smoke import fake_consumer
from tools.consumer_replay import consumer_replay as cr

if TYPE_CHECKING:
    from pathlib import Path

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)

PASS = "apply: verify: gate.clean-clone: fresh-clone gate passed in 3s (budget 10s)"


@pytest.mark.parametrize("hook_exit", [0, 1])
def test_trial_stages_apply_changes_and_runs_consumer_commit_hooks_even_after_a_clone_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hook_exit: int
) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    script = tmp_path / "engine.py"
    script.write_text(
        script.read_text().replace(
            '    state.write_text("applied")',
            '    pathlib.Path(".config").mkdir(exist_ok=True)\n'
            '    pathlib.Path(".config/pre-commit-config.yaml").write_text("repos: []\\n")\n'
            '    pathlib.Path("backend/Dockerfile.dockerignore").write_text(".git\\n")\n'
            '    state.write_text("applied")',
        )
    )
    prek = tmp_path / "prek"
    prek.write_text(
        f"#!{sys.executable}\nimport pathlib, subprocess, sys\n"
        "assert sys.argv[1:] == ['run', '-c', '.config/pre-commit-config.yaml', '--hook-stage', 'pre-commit']\n"
        "assert pathlib.Path('.config/pre-commit-config.yaml').read_text() == 'repos: []\\n'\n"
        "staged = subprocess.check_output(['git', 'diff', '--cached', '--name-only'], text=True).splitlines()\n"
        "assert 'backend/Dockerfile.dockerignore' in staged\n"
        "assert 'backend/pyproject.toml' in staged\n"
        "print('consumer commit hook verdict')\n"
        f"sys.exit({hook_exit})\n"
    )
    prek.chmod(0o755)
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is (hook_exit == 0)
    hooks = next(step for step in result["steps"] if step["name"] == "commit-hooks")
    assert hooks["exit"] == hook_exit
    if hook_exit:
        assert any("commit-hooks exit 1" in flag for flag in result["flags"])
    assert run_git(root / "a2kay", "diff", "--cached", "--name-only") == ""


@pytest.mark.parametrize("exclude", ["", r"    exclude: \.dockerignore$" + "\n"])
@pytest.mark.parametrize("config", [".pre-commit-config.yaml", ".config/pre-commit-config.yaml"])
def test_real_consumer_hooks_reject_ignore_files_unless_the_dockerfile_hook_excludes_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exclude: str, config: str
) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    lint = "import sys\nassert 'backend/Dockerfile.server' in sys.argv\nassert not any(f.endswith('.dockerignore') for f in sys.argv)\n"
    hook = (
        "repos:\n- repo: local\n  hooks:\n  - id: hadolint\n    name: image lint\n"
        f"    entry: {sys.executable} backend/lint_image.py\n    language: system\n"
        "    files: (^|/)(Dockerfile|Containerfile)|\\.Dockerfile$\n" + exclude
    )
    script = tmp_path / "engine.py"
    script.write_text(
        script.read_text().replace(
            '    state.write_text("applied")',
            '    pathlib.Path(".config").mkdir(exist_ok=True)\n'
            f"    pathlib.Path({config!r}).write_text({hook!r})\n"
            '    pathlib.Path("backend/Dockerfile.dockerignore").write_text(".git\\n")\n'
            '    pathlib.Path("backend/Dockerfile.server").write_text("FROM scratch\\n")\n'
            f'    pathlib.Path("backend/lint_image.py").write_text({lint!r})\n'
            '    state.write_text("applied")',
        )
    )
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    assert record["green"] is bool(exclude), record["consumers"]["a2kay"]
    hooks = next(step for step in record["consumers"]["a2kay"]["steps"] if step["name"] == "commit-hooks")
    assert hooks["exit"] == (0 if exclude else 1), hooks


def setup_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output: str = PASS, engine_mode: str = "ok"
) -> tuple[Path, Path, cr.Commands]:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path, "a2kay").rename(root / "a2kay")
    wired = commands(tmp_path, engine_mode)
    script = tmp_path / "engine.py"
    script.write_text(
        script.read_text(encoding="utf-8").replace(
            "    sys.exit(0)\nif state.exists()", f"    print({output!r})\n    sys.exit(0)\nif state.exists()"
        ),
        encoding="utf-8",
    )
    gate = tmp_path / "just"
    gate.write_text(f"#!{sys.executable}\nimport sys\nassert sys.argv[1:] == ['check']\nsys.exit(99)\n", encoding="utf-8")
    gate.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    return fake_shelf(tmp_path), root, replace(wired, check=("just", "check"))


def test_apply_clone_pass_supplies_the_record_and_kept_upgrade_but_never_the_next_runs_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is True
    assert result["flags"] == []
    assert result.get("check_source") == "apply-clean-clone"
    assert [step["name"] for step in result["steps"]] == ["plan", "apply", "plan-after"]
    path = cr.write_record(shelf, record)
    assert json.loads(path.read_text(encoding="utf-8"))["consumers"]["a2kay"]["check_source"] == "apply-clean-clone"
    assert cr.record_problem(shelf, record["sha"]) is None
    again = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = again["consumers"]["a2kay"]
    assert again["green"] is False
    assert result.get("upgrade_reused") is True
    assert "check_source" not in result
    assert [step["name"] for step in result["steps"]] == ["plan", "check"]
    assert result["steps"][-1]["exit"] == 99


@pytest.mark.parametrize(
    "output",
    [
        "",
        "apply: verify: gate.clean-clone: `just check` fails in a fresh clone",
        "apply: verify: gate.clean-clone: fresh-clone gate took 30s, budget 10s (queue excluded)",
        "apply: verify: gate.clean-clone: `just check` in a fresh clone timed out after 30s",
        "apply: verify: gate.clean-clone: could not copy the working tree into a fresh clone",
        "apply: verify: gate.clean-clone: fresh-clone gate passed in 3s; no budget recorded",
        "prefix " + PASS,
        " " + PASS,
        PASS.replace("apply: verify: ", ""),
        PASS + " timed out",
    ],
)
def test_only_an_anchored_budgeted_clone_pass_can_replace_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output: str) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch, output)
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is False
    assert "check_source" not in result
    assert result["steps"][-1]["name"] == "check"
    assert result["steps"][-1]["exit"] == 99


@pytest.mark.parametrize("mode", ["stuck", "pin-stays", "pre-empty"])
def test_clone_pass_does_not_replace_check_without_a_complete_upgrade_this_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch, engine_mode=mode)
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is False
    assert "check_source" not in result
    assert result["steps"][-1]["name"] == "check"


@pytest.mark.parametrize("exit_code", [1, 124, 130])
def test_nonzero_apply_after_clone_pass_still_stops_without_a_green_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    script = tmp_path / "engine.py"
    script.write_text(
        script.read_text(encoding="utf-8").replace(f"print({PASS!r})\n    sys.exit(0)", f"print({PASS!r})\n    sys.exit({exit_code})"),
        encoding="utf-8",
    )
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is False
    assert "check_source" not in result
    assert [step["name"] for step in result["steps"]] == ["plan", "apply"]


def test_clone_pass_in_plan_output_does_not_replace_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch, output="")
    script = tmp_path / "engine.py"
    script.write_text(script.read_text(encoding="utf-8") + f"\nprint({PASS!r})\n", encoding="utf-8")
    result = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)["consumers"]["a2kay"]
    assert "check_source" not in result
    assert result["steps"][-1]["name"] == "check"


@pytest.mark.parametrize("exit_code", [1, 124, 130])
def test_failed_plan_after_clone_pass_still_runs_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    script = tmp_path / "engine.py"
    script.write_text(script.read_text(encoding="utf-8") + f"\nif state.exists():\n    sys.exit({exit_code})\n", encoding="utf-8")
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is False
    assert "check_source" not in result
    assert result["steps"][-1]["name"] == "check"
    assert any(flag.startswith("plan-after exit") for flag in result["flags"])


@pytest.mark.parametrize("command", [(sys.executable, "-c", "raise SystemExit(17)"), ("just", "check", "--all"), ("just", "check-all")])
def test_custom_check_is_still_run_after_clone_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: tuple[str, ...]) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    wired = replace(wired, check=command)
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is False
    assert "check_source" not in result
    assert result["steps"][-1]["name"] == "check"
    assert result["steps"][-1]["exit"] != 0


@pytest.mark.parametrize("exit_code", [1, 2, 124, 130])
def test_initial_plan_status_allows_a_clone_verdict_but_an_interruption_requires_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    script = tmp_path / "engine.py"
    script.write_text(script.read_text(encoding="utf-8") + f"\nif not state.exists():\n    sys.exit({exit_code})\n", encoding="utf-8")
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert record["green"] is (exit_code in {1, 2})
    assert result.get("check_source") == ("apply-clean-clone" if exit_code in {1, 2} else None)
    assert result["steps"][-1]["name"] == ("plan-after" if exit_code in {1, 2} else "check")


@pytest.mark.parametrize("mode", ["preview", "upgrade"])
def test_other_modes_keep_their_own_verdict_after_clone_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    shelf, root, wired = setup_trial(tmp_path, monkeypatch)
    probe = tmp_path / "preview.py"
    probe.write_text("raise SystemExit(19)\n", encoding="utf-8")
    repo = root / "a2kay"
    (repo / "justfile").write_text('check: (steps "lint")\n', encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-qm", "gate")
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    wired = replace(wired, mode=mode, steps=(sys.executable, str(probe)))
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    result = record["consumers"]["a2kay"]
    assert "check_source" not in result
    assert record["green"] is (mode == "upgrade")
    assert result["steps"][-1]["name"] == ("preview" if mode == "preview" else "plan-after")


@pytest.mark.parametrize("queued", [False, True])
@pytest.mark.parametrize("warm", [False, True])
def test_replay_accepts_the_pass_line_emitted_by_blueprint_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, queued: bool, warm: bool
) -> None:
    profile = Profile("", (), (), (), None)
    stdout = "got the gate slot after 2s\n" if queued else ""
    if warm:
        stdout += "gate lint: skipped (receipt)\n"
    done = subprocess.CompletedProcess(["just", "check"], 0, stdout, "")
    finding = gate_clone.judge_clone(done, 3, 10, Context(tmp_path, profile))
    row = Row(
        verification.CLONE_ROW,
        "gate",
        "",
        finding.verdict,
        finding.set_up,
        finding.working,
        finding.evidence + "; working tree snapshot stages: gate 3s",
        finding.remediation,
        finding.fixed_by,
    )
    output = "apply: verify: " + verification.clone_line(Run(profile, "", (row,), ()))
    shelf, root, wired = setup_trial(tmp_path, monkeypatch, output)
    record = cr.replay(shelf, "HEAD", consumers("a2kay"), root, wired)
    assert record["green"] is True
    assert record["consumers"]["a2kay"].get("check_source") == "apply-clean-clone"
