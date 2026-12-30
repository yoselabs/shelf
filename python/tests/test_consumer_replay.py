import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tests.test_consumer_smoke import fake_consumer
from tools.consumer_replay import consumer_replay as cr

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)

ENGINE = """\
import os, pathlib, re, sys
assert os.environ.get("GATE_TEST_PRIORITY") == "1"
mode, tag, *args = sys.argv[1:]
state, pin = pathlib.Path(".replay-state"), pathlib.Path("backend/pyproject.toml")
if mode == "needs-trust" and str(pathlib.Path.cwd().resolve()) not in os.environ.get("MISE_TRUSTED_CONFIG_PATHS", "").split(os.pathsep):
    sys.exit("mise ERROR: config is not trusted")
if mode == "needs-python" and os.environ.get("UV_PYTHON") != "3.15":
    sys.exit("the engine cannot parse this project's Python")
if mode == "apply-fails" and args[0] == "apply":
    print(*(f"line {n}" for n in range(60)), sep="\\n")
    print("apply: failed; every file is back as it was before apply", file=sys.stderr)
    sys.exit(1)
if mode == "verify-red" and args[0] == "apply":
    import subprocess
    common = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True, check=True).stdout.strip()
    run = pathlib.Path(common, "gate-logs", "blueprint-verify", "run-now")
    run.mkdir(parents=True, exist_ok=True)
    (run / "lint.log").write_text("lint said why")
    print(f"gate.clean-clone: `just check` step lint, test fails in a fresh clone (3s): boom (log: {run / 'lint.log'})")
    print("apply: the gate is red")
    sys.exit(1)
if mode == "crash":
    print("blueprint: agent-doc templates unavailable: any-knowledge is missing", file=sys.stderr)
    sys.exit(3)
if mode.startswith("pre-empty"):
    if mode == "pre-empty":
        pin.write_text(re.sub(r'tag = "blueprint-v[\\d.]+"', f'tag = "{tag}"', pin.read_text()))
    print("State: current\\n\\nPlan:\\n  nothing to write\\nDigest: d0\\nNext: nothing to write")
    sys.exit(0)
if args[0] == "apply":
    if args[2] != "d1":
        sys.exit(2)
    state.write_text("applied")
    if mode != "pin-stays":
        pin.write_text(re.sub(r'tag = "blueprint-v[\\d.]+"', f'tag = "{tag}"', pin.read_text()))
    sys.exit(0)
if state.exists() and mode != "stuck":
    print("State: current\\n\\nPlan:\\n  nothing to write\\nDigest: d2\\nNext: nothing to write")
else:
    print("State: stale\\n\\nPlan:\\n  would write: x\\nDigest: d1\\nNext: blueprint apply --approve d1")
"""
SHELF_PYPROJECT = '[project]\nname = "blueprint"\nversion = "0.50.0"\n'


def run_git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def fake_shelf(tmp_path: Path) -> Path:
    shelf = tmp_path / "shelf"
    (shelf / "packages" / "blueprint").mkdir(parents=True)
    (shelf / "packages" / "blueprint" / "pyproject.toml").write_text(SHELF_PYPROJECT, encoding="utf-8")
    (shelf / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*"]\n')
    (shelf / "packages/any-knowledge").mkdir()
    (shelf / "packages/any-knowledge/pyproject.toml").write_text('[project]\nname="any-knowledge"\n')
    subprocess.run(["git", "init", "-q", "-b", "main", str(shelf)], check=True)
    run_git(shelf, "add", ".")
    run_git(shelf, "commit", "-q", "-m", "candidate")
    return shelf


def commands(tmp_path: Path, mode: str, check_exit: int = 0) -> cr.Commands:
    script = tmp_path / "engine.py"
    script.write_text(ENGINE, encoding="utf-8")
    probe = (sys.executable, "-c", f"import sys; sys.exit({check_exit})")
    return cr.Commands(engine=lambda found: (sys.executable, str(script), mode, found.tag), check=probe)


def consumers(*names: str) -> list[cr.Consumer]:
    return [cr.Consumer(name=name, project="backend") for name in names]


def replay_in(tmp_path: Path, mode: str = "ok", check_exit: int = 0, names: tuple[str, ...] = ("consumer",)) -> cr.Record:
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    if "consumer" in names and not (root / "consumer").exists():
        fake_consumer(tmp_path).rename(root / "consumer")
    shelf = fake_shelf(tmp_path)
    return cr.replay(shelf, "HEAD", consumers(*names), root, commands(tmp_path, mode, check_exit))


def test_a_consumer_that_plans_applies_empties_and_checks_green_makes_a_green_record(tmp_path: Path) -> None:
    record = replay_in(tmp_path)
    assert record["green"] is True
    assert record["version"] == "0.50.0"
    assert record["tag"] == "blueprint-v0.50.0"
    assert record["consumers"]["consumer"]["flags"] == []
    steps = [step["name"] for step in record["consumers"]["consumer"]["steps"]]
    assert steps == ["plan", "apply", "plan-after", "check"]


def test_the_consumer_checkout_and_the_real_shelf_stay_untouched(tmp_path: Path) -> None:
    replay_in(tmp_path)
    consumer = tmp_path / "root" / "consumer"
    assert run_git(consumer, "worktree", "list").count("\n") == 1
    assert not (consumer / ".replay-state").exists()
    assert run_git(tmp_path / "shelf", "tag", "--list") == ""


@pytest.mark.parametrize(
    ("mode", "check_exit", "flag"),
    [
        ("stuck", 0, "plan is not empty after apply"),
        ("ok", 3, " exit 3"),
        ("pin-stays", 0, "no shelf pin moved to blueprint-v0.50.0"),
    ],
)
def test_every_deviation_is_a_named_flag_and_the_record_is_red(tmp_path: Path, mode: str, check_exit: int, flag: str) -> None:
    record = replay_in(tmp_path, mode, check_exit)
    assert record["green"] is False
    assert any(flag in line for line in record["consumers"]["consumer"]["flags"])


def test_a_first_plan_with_nothing_to_write_is_judged_by_pin_and_check_not_flagged_for_lacking_an_apply(tmp_path: Path) -> None:
    record = replay_in(tmp_path, "pre-empty")
    assert record["consumers"]["consumer"]["flags"] == []
    assert [step["name"] for step in record["consumers"]["consumer"]["steps"]] == ["plan", "check"]


def test_an_empty_first_plan_whose_pin_is_not_on_the_candidate_is_still_a_flag(tmp_path: Path) -> None:
    record = replay_in(tmp_path, "pre-empty-pin-stays")
    assert any("no shelf pin moved" in line for line in record["consumers"]["consumer"]["flags"])


def test_a_plan_that_prints_no_digest_names_its_exit_and_what_it_said(tmp_path: Path) -> None:
    flags = replay_in(tmp_path, "crash")["consumers"]["consumer"]["flags"]
    assert len(flags) == 1
    assert "first plan (exit 3)" in flags[0]
    assert "any-knowledge is missing" in flags[0]


def test_a_failing_step_keeps_the_tail_of_its_output_and_a_full_log(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    logs = tmp_path / "logs"
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, replace(commands(tmp_path, "apply-fails"), logs=logs))
    steps = {step["name"]: step for step in record["consumers"]["consumer"]["steps"]}
    tail = steps["apply"]["tail"]
    assert isinstance(tail, list)
    assert len(tail) == cr.TAIL_LINES
    assert str(tail[-1]).startswith("apply: failed")
    assert "line 59" in str(tail[-2])
    assert Path(str(steps["apply"]["log"])).read_text(encoding="utf-8").count("line ") >= 60
    assert "tail" not in steps["plan"]


def test_a_red_steps_gate_logs_outlive_the_throwaway_tree_and_the_record_names_them(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    write = (
        "import pathlib, subprocess, sys; "
        "git = subprocess.check_output(['git', 'rev-parse', '--absolute-git-dir'], text=True).strip(); "
        "run = pathlib.Path(git, 'gate-logs', 'run-1'); run.mkdir(parents=True); "
        "(run / 'ui-browser.log').write_text('the real cause'); sys.exit(1)"
    )
    red = replace(commands(tmp_path, "ok"), check=(sys.executable, "-c", write), logs=tmp_path / "logs")
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, red)
    check = record["consumers"]["consumer"]["steps"][-1]
    kept = Path(str(check["gate_logs"]))
    assert kept.parent == tmp_path / "logs"
    assert (kept / "run-1" / "ui-browser.log").read_text(encoding="utf-8") == "the real cause"


def test_the_engine_runs_in_a_tree_whose_mise_config_is_trusted_for_that_throwaway_tree_only(tmp_path: Path) -> None:
    assert replay_in(tmp_path, "needs-trust")["consumers"]["consumer"]["flags"] == []


def test_the_engine_runs_under_the_python_the_consumer_pins_so_it_can_parse_its_source(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    repo = fake_consumer(tmp_path).rename(root / "consumer")
    (repo / "backend" / ".python-version").write_text("3.15\n", encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-q", "-m", "pin")
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    assert replay_in(tmp_path, "needs-python")["green"] is True


def test_the_real_engine_command_carries_the_agent_doc_templates_the_plan_reads(tmp_path: Path) -> None:
    shelf = fake_shelf(tmp_path)
    found = cr.Candidate(shelf, "sha", "1.0.0", "blueprint-v1.0.0")
    argv = cr.real_commands().engine(found)
    assert str(shelf / "packages" / "any-knowledge") in argv
    assert argv[-1] == "blueprint"
    fresh = {argv[i + 1] for i, word in enumerate(argv) if word == "--reinstall-package"}
    assert {"blueprint", "any-knowledge"} <= fresh


def test_mise_trusts_the_throwaway_tree_and_the_candidate_clone_only(tmp_path: Path) -> None:
    found = cr.Candidate(tmp_path / "clone", "sha", "1.0.0", "blueprint-v1.0.0")
    trusted = cr.trusted_paths(tmp_path / "tree", found).split(os.pathsep)
    assert trusted == [str((tmp_path / "tree").resolve()), str((tmp_path / "clone").resolve())]


def test_a_consumer_missing_on_this_machine_is_a_flag_not_a_skip(tmp_path: Path) -> None:
    record = replay_in(tmp_path, names=("consumer", "ghost"))
    assert record["green"] is False
    assert any("not found" in line for line in record["consumers"]["ghost"]["flags"])
    assert record["consumers"]["consumer"]["flags"] == []


def test_the_record_is_written_under_the_sha_it_judged_and_read_back(tmp_path: Path) -> None:
    record = replay_in(tmp_path)
    shelf = tmp_path / "shelf"
    path = cr.write_record(shelf, record)
    assert path == shelf / cr.RECORD_DIR / f"{record['sha']}.json"
    assert json.loads(path.read_text(encoding="utf-8"))["green"] is True
    assert "a2kay" in (cr.record_problem(shelf, record["sha"]) or "")


def test_no_record_or_a_red_one_is_a_problem_naming_the_command(tmp_path: Path) -> None:
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    assert "no replay record" in (cr.record_problem(shelf, "abc") or "")
    failed: cr.ConsumerResult = {"steps": [], "flags": ["boom"]}
    cr.write_record(
        shelf, {"sha": "abc", "ref": "HEAD", "version": "1.0.0", "tag": "v", "green": False, "consumers": {"x": failed}, "at": ""}
    )
    message = cr.record_problem(shelf, "abc") or ""
    assert "x: boom" in message
    assert "consumer_replay.py" in message


def test_the_candidate_tag_exists_only_in_the_scratch_clone(tmp_path: Path) -> None:
    shelf = fake_shelf(tmp_path)
    sha = run_git(shelf, "rev-parse", "HEAD")
    with cr.candidate(shelf, "HEAD", tmp_path / "scratch") as found:
        assert (found.version, found.tag, found.sha) == ("0.50.0", "blueprint-v0.50.0", sha)
        assert run_git(found.path, "rev-parse", f"{found.tag}^{{commit}}") == sha
    assert run_git(shelf, "tag", "--list") == ""


def test_the_github_url_of_the_shelf_resolves_to_the_scratch_clone_through_the_xdg_config(tmp_path: Path) -> None:
    shelf = fake_shelf(tmp_path)
    with cr.candidate(shelf, "HEAD", tmp_path / "scratch") as found:
        env = cr.redirect_env(tmp_path / "xdg", found.path)
        done = subprocess.run(
            ["git", "ls-remote", "--tags", "https://github.com/yoselabs/shelf"],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, **env},
            cwd=tmp_path,
        )
        assert found.tag in done.stdout
        assert cr.redirect_works(env, found, tmp_path)
        assert env["UV_NO_GITHUB_FAST_PATH"] == "1"
        assert env["GATE_BACKGROUND"] == "1"


def test_the_consumer_list_is_data(tmp_path: Path) -> None:
    config = tmp_path / "consumers.toml"
    config.write_text('[[consumer]]\nname = "a"\nproject = "backend"\n[[consumer]]\nname = "b"\nproject = "."\n', encoding="utf-8")
    assert cr.load_consumers(config) == [cr.Consumer("a", "backend"), cr.Consumer("b", ".")]


def test_release_trials_default_to_a2kay_and_other_consumers_are_named() -> None:
    available = cr.load_consumers(cr.CONFIG)
    assert [c.name for c in cr.select_consumers(available, [])] == ["a2kay"]
    assert [c.name for c in cr.select_consumers(available, ["ogy", "fda-docs-agent"])] == ["ogy", "fda-docs-agent"]
    with pytest.raises(ValueError, match="unknown consumer"):
        cr.select_consumers(available, ["missing"])


def test_help_exits_zero_and_prints_usage() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "tools/consumer_replay/consumer_replay.py", "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "usage" in done.stdout


def test_a_candidate_whose_version_is_already_released_elsewhere_is_replayed_under_the_next_one(tmp_path: Path) -> None:
    shelf = fake_shelf(tmp_path)
    run_git(shelf, "tag", "-a", "blueprint-v0.50.0", "-m", "released")
    run_git(shelf, "commit", "-q", "--allow-empty", "-m", "later work")
    sha = run_git(shelf, "rev-parse", "HEAD")
    with cr.candidate(shelf, "HEAD", tmp_path / "scratch") as found:
        assert (found.version, found.tag, found.sha) == ("0.50.1", "blueprint-v0.50.1", sha)
        declared = run_git(found.path, "show", f"{found.tag}:packages/blueprint/pyproject.toml")
        assert 'version = "0.50.1"' in declared
    assert run_git(shelf, "rev-parse", "HEAD") == sha


def test_a_run_of_part_of_the_consumers_never_writes_the_record_the_tag_reads(tmp_path: Path) -> None:
    record = replay_in(tmp_path)
    shelf = tmp_path / "shelf"
    cr.write_record(shelf, record, mode="partial")
    assert "no replay record" in (cr.record_problem(shelf, record["sha"]) or "")


MEETING = """\
import pathlib, sys, time, uuid
room = pathlib.Path(sys.argv[1])
(room / uuid.uuid4().hex).touch()
for _ in range(200):
    if len(list(room.iterdir())) >= 2:
        sys.exit(0)
    time.sleep(0.05)
sys.exit("nobody else was checking at the same time")
"""


def test_consumers_are_replayed_at_the_same_time_each_from_its_own_copy_of_the_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATE_SLOTS", "2")
    root = tmp_path / "root"
    root.mkdir()
    for name in ("one", "two"):
        fake_consumer(tmp_path / f"make-{name}").rename(root / name)
    room = tmp_path / "room"
    room.mkdir()
    script, meeting = tmp_path / "engine.py", tmp_path / "meeting.py"
    script.write_text(ENGINE, encoding="utf-8")
    meeting.write_text(MEETING, encoding="utf-8")
    seen: list[Path] = []

    def engine(found: cr.Candidate) -> tuple[str, ...]:
        seen.append(found.path)
        return (sys.executable, str(script), "ok", found.tag)

    both = cr.Commands(engine=engine, check=(sys.executable, str(meeting), str(room)))
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("one", "two"), root, both)
    assert [record["consumers"][name]["flags"] for name in ("one", "two")] == [[], []]
    assert list(record["consumers"]) == ["one", "two"]
    assert len(set(seen)) == 2
    assert all(path.parent.parent == Path(os.environ["SHELF_REPLAY_SCRATCH"]) for path in seen)
    assert all(not path.exists() for path in seen)


@pytest.mark.parametrize(("env", "mdatp", "slots"), [({"GATE_SLOTS": "3"}, None, 3), ({}, "found", 2), ({}, None, 5)])
def test_no_more_consumers_run_at_once_than_this_box_runs_gates(env: dict[str, str], mdatp: str | None, slots: int) -> None:
    assert cr.gate_slots(env, lambda _name: mdatp) == slots


def test_a_red_verification_keeps_the_gate_logs_of_this_run_and_names_the_failing_steps(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    older = root / "consumer" / ".git" / "gate-logs" / "blueprint-verify" / "run-before"
    older.mkdir(parents=True)
    (older / "lint.log").write_text("stale", encoding="utf-8")
    wired = replace(commands(tmp_path, "verify-red"), logs=tmp_path / "logs")
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)
    result = record["consumers"]["consumer"]
    [flag] = result["flags"]
    assert "failing steps: lint, test" in flag
    [step] = [s for s in result["steps"] if s["name"] == "apply"]
    kept = Path(str(step["gate_logs"])) / "blueprint-verify"
    assert (kept / "run-now" / "lint.log").read_text(encoding="utf-8") == "lint said why"
    assert not (kept / "run-before").exists()


def test_a_red_check_names_every_failing_step(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    fake_consumer(tmp_path).rename(root / "consumer")
    said = "print('FAIL lint (exit 1) 2s | log a'); print('FAIL build-check (exit 2) 1s | log b'); print('gate FAIL'); raise SystemExit(1)"
    wired = replace(commands(tmp_path, "ok"), check=(sys.executable, "-c", said))
    record = cr.replay(fake_shelf(tmp_path), "HEAD", consumers("consumer"), root, wired)
    [flag] = record["consumers"]["consumer"]["flags"]
    assert "failing steps: lint, build-check" in flag
