"""The consumer smoke: a real consumer's gate run against this shelf tree before a blueprint tag."""

import subprocess
import sys
from pathlib import Path

import pytest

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


MAP = """[renamed]
settings-base = "layered-config"

[renamed_imports]
settings-base = { old = "settings_base", new = "layered_config.env" }
"""
RENAMED_PYPROJECT = """[project]
name = "tiny"
dependencies = [
    "settings-base",
]

[tool.uv.sources]
settings-base = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/settings-base", tag = "blueprint-v0.37.0" }
"""


def fake_shelf(tmp_path: Path, exports: str = "class SecretsFileModeError: ...\nclass SecretsFileSource: ...\n") -> Path:
    """A shelf tree holding the rename map and the new package's module."""
    shelf = tmp_path / "shelf"
    table = shelf / "packages" / "blueprint" / "src" / "blueprint"
    table.mkdir(parents=True)
    (table / "shelf_sources.toml").write_text(MAP, encoding="utf-8")
    module = shelf / "packages" / "layered-config" / "src" / "layered_config"
    module.mkdir(parents=True)
    (module / "env.py").write_text(exports, encoding="utf-8")
    return shelf


def renamed_consumer(tmp_path: Path, source: str) -> Path:
    """A consumer still on the old package name, one module importing it."""
    consumer = fake_consumer(tmp_path)
    (consumer / "backend" / "pyproject.toml").write_text(RENAMED_PYPROJECT, encoding="utf-8")
    package = consumer / "backend" / "src" / "tiny"
    package.mkdir(parents=True)
    (package / "config.py").write_text(source, encoding="utf-8")
    git(consumer, "add", ".")
    git(consumer, "commit", "-q", "-m", "old name")
    git(consumer, "push", "-q", "origin", "main")
    return consumer


def snapshot(seen: Path) -> list[str]:
    code = (
        "import pathlib; r = pathlib.Path('backend'); "
        f"pathlib.Path({str(seen)!r}).write_text(r.joinpath('pyproject.toml').read_text() + r.joinpath('src/tiny/config.py').read_text())"
    )
    return [sys.executable, "-c", code]


def probe(code: int) -> list[str]:
    return [sys.executable, "-c", f"import sys; sys.exit({code})"]


def test_repoint_rewrites_only_shelf_sources_to_paths_under_the_shelf(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT, encoding="utf-8")
    assert consumer_smoke.repoint(pyproject, Path("/shelf")) == 1
    text = pyproject.read_text(encoding="utf-8")
    assert 'blueprint = { path = "/shelf/packages/blueprint", editable = true }' in text
    assert "example.com/else" in text


def test_a_green_gate_exits_zero_and_leaves_the_consumer_untouched(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    consumer = fake_consumer(tmp_path)
    seen = tmp_path / "seen.txt"
    reader = [
        sys.executable,
        "-c",
        f"import pathlib; pathlib.Path({str(seen)!r}).write_text(pathlib.Path('backend/pyproject.toml').read_text())",
    ]
    shelf = fake_shelf(tmp_path)
    assert consumer_smoke.smoke(consumer, shelf, [reader, probe(0)]) == 0
    assert f'path = "{shelf}/packages/blueprint"' in seen.read_text(encoding="utf-8")
    assert (consumer / "backend" / "pyproject.toml").read_text(encoding="utf-8") == PYPROJECT
    assert "exit 0" in capsys.readouterr().out


def test_a_failing_command_fails_the_smoke_and_the_worktree_is_removed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    consumer = fake_consumer(tmp_path)
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [probe(3), probe(0)]) == 1
    out = capsys.readouterr().out
    assert "exit 3" in out
    assert "exit 0" in out  # every command still runs and reports
    listing = subprocess.run(["git", "-C", str(consumer), "worktree", "list"], capture_output=True, text=True, check=True).stdout
    assert len(listing.strip().splitlines()) == 1


def noisy(tmp_path: Path, rows: list[str], passing: int) -> list[str]:
    """A command that prints the failing rows first and many passing lines after them, then exits 1 (the 2026-12-01 audit)."""
    lines = [*rows, *[f"table row {n} passing" for n in range(passing)]]
    text = tmp_path / "audit.txt"  # the text is read from a file so the command line (echoed in the report) does not hold it
    text.write_text("\n".join(lines), encoding="utf-8")
    return [sys.executable, "-c", f"import sys; print(open({str(text)!r}).read()); sys.exit(1)"]


def test_a_failure_prints_its_failing_rows_first_even_when_passing_lines_follow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    consumer = fake_consumer(tmp_path)
    cmd = noisy(tmp_path, ["row layout.new-row failing: evidence X", "row stack.y not set up: no justfile"], 80)
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [probe(0), cmd]) == 1
    out = capsys.readouterr().out
    assert "layout.new-row failing: evidence X" in out
    assert "stack.y not set up: no justfile" in out
    summary = out.index("consumer-smoke: FAILED")
    assert summary < out.index("exit 1 in")  # the evidence precedes the exit line
    assert out.count("layout.new-row failing") == 1


def test_a_failure_without_row_words_still_shows_the_output_tail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    consumer = fake_consumer(tmp_path)
    boom = [sys.executable, "-c", "import sys; print('Traceback boom'); sys.exit(2)"]
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [boom]) == 1
    assert "Traceback boom" in capsys.readouterr().out


def test_failing_rows_picks_only_failing_and_not_set_up_lines() -> None:
    text = "a passing\nb failing: why\nc not set up: why\nd not checked\n"
    assert consumer_smoke.failing_rows(text) == ["b failing: why", "c not set up: why"]


def test_help_exits_zero_and_prints_usage() -> None:
    done = subprocess.run(
        [sys.executable, "-I", "tools/consumer_smoke/consumer_smoke.py", "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "usage" in done.stdout


def test_a_renamed_package_is_repointed_and_its_imports_rewritten_in_the_worktree_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    consumer = renamed_consumer(tmp_path, "from settings_base import SecretsFileModeError, SecretsFileSource\n")
    shelf, seen = fake_shelf(tmp_path), tmp_path / "seen.txt"
    assert consumer_smoke.smoke(consumer, shelf, [snapshot(seen)]) == 0
    text = seen.read_text(encoding="utf-8")
    assert f'layered-config = {{ path = "{shelf}/packages/layered-config", editable = true }}' in text
    assert '    "layered-config",' in text
    assert "settings-base" not in text
    assert "from layered_config.env import SecretsFileModeError, SecretsFileSource" in text
    assert "renamed settings-base -> layered-config" in capsys.readouterr().out
    assert "from settings_base import" in (consumer / "backend" / "src" / "tiny" / "config.py").read_text(encoding="utf-8")


def test_a_name_the_new_module_lacks_fails_the_smoke_naming_it(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    consumer = renamed_consumer(tmp_path, "from settings_base import SecretsFileSource, Vanished\n")
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [probe(0)]) == 1
    out = capsys.readouterr().out
    assert "Vanished" in out
    assert "layered_config.env" in out
    assert "exit 0" not in out  # nothing runs against a half-renamed tree


def test_a_plain_import_of_the_old_module_is_aliased_and_its_attributes_checked(tmp_path: Path) -> None:
    consumer = renamed_consumer(tmp_path, "import settings_base\nsettings_base.SecretsFileSource\n")
    seen = tmp_path / "seen.txt"
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [snapshot(seen)]) == 0
    assert "import layered_config.env as settings_base" in seen.read_text(encoding="utf-8")


def test_a_renamed_package_with_no_import_row_is_repointed_without_touching_imports(tmp_path: Path) -> None:
    shelf = fake_shelf(tmp_path)
    table = shelf / "packages" / "blueprint" / "src" / "blueprint" / "shelf_sources.toml"
    table.write_text('[renamed]\nsettings-base = "layered-config"\n', encoding="utf-8")
    consumer, seen = renamed_consumer(tmp_path, "from settings_base import X\n"), tmp_path / "seen.txt"
    assert consumer_smoke.smoke(consumer, shelf, [snapshot(seen)]) == 0
    assert "from settings_base import X" in seen.read_text(encoding="utf-8")


def test_a_consumer_declaration_the_engine_refuses_is_a_named_finding_not_an_engine_break(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    consumer = fake_consumer(tmp_path)
    refusal = [sys.executable, "-c", "import sys; print('blueprint: unit repo: reads `contract/**` matches nothing'); sys.exit(2)"]
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [refusal, probe(0)]) == 0
    out = capsys.readouterr().out
    assert "consumer-smoke: FINDING (the consumer's own declaration, not an engine break)" in out
    assert "reads `contract/**` matches nothing" in out


def test_a_crash_that_also_prints_a_finding_line_is_still_an_engine_break(tmp_path: Path) -> None:
    consumer = fake_consumer(tmp_path)
    text = "blueprint: unit a: reads `x` matches nothing\\nTraceback (most recent call last)"
    crash = [sys.executable, "-c", f"import sys; print('{text}'); sys.exit(2)"]
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [crash]) == 1


def test_the_audit_reads_the_consumer_as_it_is_with_its_own_git_sources(tmp_path: Path) -> None:
    consumer = renamed_consumer(tmp_path, "from settings_base import SecretsFileSource\n")
    seen = tmp_path / "audit.txt"
    code = f"import pathlib; pathlib.Path({str(seen)!r}).write_text(pathlib.Path('backend/pyproject.toml').read_text())"
    assert consumer_smoke.smoke(consumer, fake_shelf(tmp_path), [probe(0)], audit=[[sys.executable, "-c", code]]) == 0
    assert (
        seen.read_text(encoding="utf-8") == RENAMED_PYPROJECT
    )  # the engine classifies git sources only; path sources read as unclassifiable


def test_an_upgrade_plan_the_consumer_still_owes_is_a_finding_unless_a_row_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    consumer, shelf = fake_consumer(tmp_path), fake_shelf(tmp_path)
    plan = "State: stale\\n    +- a diff line that says failing\\nNext: blocked: shelf pins: cannot be read"
    stale = [sys.executable, "-c", f"import sys; print('{plan}'); sys.exit(1)"]
    assert consumer_smoke.smoke(consumer, shelf, [probe(0)], audit=[stale]) == 0
    assert "Next: blocked: shelf pins" in capsys.readouterr().out
    row = [sys.executable, "-c", "import sys; print('Next: x\\nrow layout.y failing: z'); sys.exit(1)"]
    assert consumer_smoke.smoke(consumer, shelf, [probe(0)], audit=[row]) == 1
