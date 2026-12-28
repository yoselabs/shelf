from __future__ import annotations

import ast
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from tests.test_consumer_replay import commands, consumers, fake_shelf, replay_in, run_git
from tests.test_consumer_smoke import fake_consumer
from tools.consumer_replay import consumer_replay as cr


def test_preview_record_never_satisfies_the_release_tag(tmp_path: Path) -> None:
    record = replay_in(tmp_path)
    shelf = tmp_path / "shelf"
    path = cr.write_record(shelf, record, mode="preview")
    assert path.name == f"{record['sha']}.preview.json"
    assert "no replay record" in (cr.record_problem(shelf, record["sha"]) or "")


def test_preview_cli_help_and_engine_verification_seam() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "tools/consumer_replay/consumer_replay.py", "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "--preview" in done.stdout
    source = Path("packages/blueprint/src/blueprint/apply_write.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert any(isinstance(node, ast.FunctionDef) and node.name == "_verify_once" for node in tree.body)
    engine = cr.real_commands(mode="preview").engine(cr.Candidate(Path("/candidate"), "sha", "1", "v"))
    assert engine[-2] == "python"
    assert engine[-1].endswith("preview_apply.py")


def test_preview_forces_lint_and_dependencies_without_tests_or_gate_slots(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    repo = fake_consumer(tmp_path).rename(root / "consumer")
    (repo / "justfile").write_text(
        'check: (steps "test" "lint-changed")\n'
        'check-all: (steps-all "test-all" "lint" "deps-all" "frontend::test" "repo:ui-browser" "images" "generated-api" "build-check")\n'
        "steps-all +names:\n    uv run python -m gate_runner steps --all {{ names }}\n"
    )
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-qm", "gate")
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    probe = tmp_path / "preview_gate.py"
    probe.write_text(
        "import os, pathlib, sys\n"
        "assert os.environ['GATE_SLOTS'] == '0'\n"
        "candidate = pathlib.Path('.replay-state').exists()\n"
        "assert sys.argv[1:] == (['steps-all', 'lint', 'deps-all'] if candidate else ['steps-all', sys.argv[-1]])\n"
        "if candidate:\n"
        "    print('FAIL lint (exit 1) 1s | log lint.log')\n"
        "    print('FAIL deps-all (exit 1) 1s | log deps-all.log')\n"
        "    sys.exit(1)\n"
    )
    wired = replace(commands(tmp_path, "ok"), mode="preview", steps=(sys.executable, str(probe)))
    record = cr.replay(fake_shelf(tmp_path), "main", consumers("consumer"), root, wired)
    result = record["consumers"]["consumer"]
    assert record["ref"] == "main"
    assert record["green"] is False
    assert {cause["failure"] for cause in result.get("causes", [])} == {"lint", "deps-all"}
    assert {cause["cause"] for cause in result.get("causes", [])} == {"new with this release"}
    assert "check" not in [step["name"] for step in result["steps"]]


def test_preview_wrapper_skips_verification_and_preserves_cli_help(tmp_path: Path) -> None:
    package = tmp_path / "blueprint"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "apply_write.py").write_text("def _verify_once(*args):\n    raise AssertionError('verification ran')\n")
    (package / "__main__.py").write_text(
        "import argparse\nfrom blueprint import apply_write\n"
        "def main():\n"
        "    assert apply_write._verify_once(None, None, None, None) == (0, '')\n"
        "    argparse.ArgumentParser().parse_args()\n"
        "    return 0\n"
    )
    wrapper = Path("tools/consumer_replay/preview_apply.py").resolve()
    arguments: tuple[tuple[str, ...], ...] = ((), ("--help",))
    for args in arguments:
        done = subprocess.run(
            [sys.executable, str(wrapper), *args],
            env={"PYTHONPATH": str(tmp_path)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        if args:
            assert "usage" in done.stdout


@pytest.mark.parametrize("after_exit", [0, 1])
@pytest.mark.parametrize("gate_exit", [0, 1])
@pytest.mark.parametrize("row_output", ["", "apply: failing rows after verification: tools.deptry", "    tools.deptry: unused import"])
def test_preview_keeps_applied_row_flags_and_still_compares_gate_steps(
    tmp_path: Path, after_exit: int, gate_exit: int, row_output: str
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    repo = fake_consumer(tmp_path).rename(root / "consumer")
    (repo / "justfile").write_text('check: (steps "lint-changed" "deps" "test")\n', encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-qm", "gate")
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    wired = commands(tmp_path, "ok")
    script = tmp_path / "engine.py"
    source = script.read_text(encoding="utf-8")
    source = source.replace(
        "    sys.exit(0)\nif state.exists()",
        f"    print({row_output!r})\n"
        "    print('apply: applied, 1 rows left')\n"
        "    print('blueprint: plan done 2s', file=sys.stderr)\n"
        "    sys.exit(1)\n"
        f"if state.exists() and {after_exit}:\n"
        "    print('State: failing\\n\\nPlan:\\n  nothing to write\\n  owner (1):\\n    tools.deptry: unused import\\nDigest: d2')\n"
        "    sys.exit(1)\n"
        "if state.exists()",
    )
    script.write_text(source, encoding="utf-8")
    probe = tmp_path / "preview_gate.py"
    probe.write_text(
        "import os, pathlib, sys\n"
        "assert os.environ['GATE_SLOTS'] == '0'\n"
        "candidate = pathlib.Path('.replay-state').exists()\n"
        "if candidate:\n"
        "    assert sys.argv[1:] == ['steps', 'lint', 'deps-all']\n"
        f"    if {gate_exit}:\n"
        "        print('FAIL lint (exit 1) 1s | log lint.log')\n"
        "        print('FAIL deps-all (exit 1) 1s | log deps-all.log')\n"
        "        sys.exit(1)\n",
        encoding="utf-8",
    )
    wired = replace(wired, mode="preview", steps=(sys.executable, str(probe)))
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)
    result = record["consumers"]["consumer"]
    names = [step["name"] for step in result["steps"]]
    assert names[:4] == ["plan", "apply", "plan-after", "preview"]
    assert record["green"] is False
    apply_flag = next(flag for flag in result["flags"] if flag.startswith("apply exit"))
    assert "apply: applied, 1 rows left" in apply_flag
    if row_output:
        assert "tools.deptry" in apply_flag
    assert "plan done" not in apply_flag
    causes = {cause["failure"]: cause["cause"] for cause in result.get("causes", [])}
    assert causes["apply"] == "unknown"
    if after_exit:
        assert causes["plan-after"] == "unknown"
    if gate_exit:
        assert causes["lint"] == causes["deps-all"] == "new with this release"
        assert names[4:] == ["baseline:lint", "baseline:deps-all"]
    else:
        assert not any(str(name).startswith("baseline") for name in names)


def test_preview_engine_crash_stays_new_and_stops_before_gate_steps(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    wired = commands(tmp_path, "apply-fails")
    script = tmp_path / "engine.py"
    source = script.read_text(encoding="utf-8")
    script.write_text(
        source.replace("apply: failed; every file is back as it was before apply", "BlueprintError: engine crashed"), encoding="utf-8"
    )
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, replace(wired, mode="preview"))
    result = record["consumers"]["consumer"]
    assert record["green"] is False
    assert [step["name"] for step in result["steps"]] == ["plan", "apply"]
    assert result.get("causes") == [{"failure": "apply", "cause": "new with this release"}]
