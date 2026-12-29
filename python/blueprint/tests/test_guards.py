from __future__ import annotations

import ast
import subprocess
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from blueprint import guards_gate, protected, render, size, values

if TYPE_CHECKING:
    from pathlib import Path

STATE = ".config/blueprint.toml"
DECLARED = """[[values]]
name = "Guardrails beat discipline"
tag = "G"
text = "Make the wrong state impossible to write."

[[values]]
name = "Simple"
tag = ""
text = "Fewer ideas."

[[protected]]
path = "tests/rules/*.json"
may = "its own change to a surface"
stop = "any diff the task did not cause"
"""


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True, timeout=60)


def _repo(root: Path, state: str = "") -> Path:
    (root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0"\n')
    (root / "uv.lock").write_text("")
    (root / ".config").mkdir()
    (root / STATE).write_text(state)
    return root


def _with_upstream(root: Path) -> Path:
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "branch", "upstream")
    _git(root, "branch", "--set-upstream-to=upstream", "main")
    return root


def test_values_render_ranked_with_the_table_and_the_state_file_as_a_row(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    text = values.render(root)
    assert text is not None
    assert "1. G **Guardrails beat discipline.** Make the wrong state impossible to write." in text
    assert "2. **Simple.** Fewer ideas." in text
    assert "If two clash, the lower number loses" in text
    assert "| `tests/rules/*.json` | its own change to a surface | any diff the task did not cause |" in text
    assert f"| `{STATE}` | nothing |" in text


def test_a_repo_that_declares_nothing_renders_no_region_no_part_and_no_step(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert values.render(root) is None
    assert guards_gate.part(root) is None
    assert not any("guards" in name for name in render.parts(root))
    render.write(root)
    assert not (root / "AGENTS.md").exists()


def test_the_region_is_written_between_its_markers_and_a_hand_edit_is_drift(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    (root / "AGENTS.md").write_text("# AGENTS.md\n\nMine.\n")
    assert values.drift(root)
    render.write(root)
    assert not values.drift(root)
    text = (root / "AGENTS.md").read_text()
    assert text.startswith("# AGENTS.md\n\nMine.\n\n" + values.BEGIN)
    (root / "AGENTS.md").write_text(text.replace("Fewer ideas.", "More ideas."))
    assert any("differs" in line for line in render.drift(root))


def test_declared_protected_files_add_the_step_and_the_part(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    assert [s.name for s in guards_gate.steps(root)] == ["protected"]
    assert "blueprint.protected" in render.parts(root)[".config/blueprint/guards.just"]
    assert "size" not in [s.name for s in guards_gate.steps(root)]


def test_shelf_size_in_pyproject_adds_the_size_step_and_its_whole_form(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0"\n[tool.shelf-size]\ncode-file = 400\n[tool.blueprint.gate]\nrelease-gate = true\n'
    )
    part = render.parts(root)[".config/blueprint/guards.just"]
    assert [s.name for s in guards_gate.steps(root)] == ["size"]
    assert "blueprint.size" in part
    assert "size-all" in part


def test_a_changed_protected_file_fails_and_names_the_path(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    (root / "tests/rules").mkdir(parents=True)
    (root / "tests/rules/surfaces.json").write_text("{}")
    _with_upstream(root)
    assert protected.main(["--repo", str(root)]) == 0
    (root / "tests/rules/surfaces.json").write_text('{"a": 1}')
    assert protected.main(["--repo", str(root)]) == 1
    assert protected.main(["--repo", str(root), "--approved", "tests/rules/surfaces.json"]) == 0


def test_a_deleted_or_new_protected_file_is_a_change(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    (root / "tests/rules").mkdir(parents=True)
    (root / "tests/rules/surfaces.json").write_text("{}")
    _with_upstream(root)
    (root / "tests/rules/surfaces.json").unlink()
    (root / "tests/rules/new.json").write_text("{}")
    assert protected.changed(root, protected.base_of(root) or "") == ["tests/rules/new.json", "tests/rules/surfaces.json"]
    assert protected.main(["--repo", str(root)]) == 1


@pytest.mark.parametrize("edit", ["empty", "delete"])
def test_an_agent_cannot_shorten_or_remove_the_list_that_judges_it(tmp_path: Path, edit: str) -> None:
    root = _with_upstream(_repo(tmp_path, DECLARED))
    assert protected.main(["--repo", str(root)]) == 0
    if edit == "empty":
        (root / STATE).write_text("")
    else:
        (root / STATE).unlink()
    assert protected.main(["--repo", str(root)]) == 1
    assert protected.main(["--repo", str(root), "--approved", STATE]) == 0


def test_the_owner_approves_by_naming_the_path_never_a_pattern() -> None:
    changed = ["tests/rules/a.json", "tests/rules/b.json"]
    patterns = ["tests/rules/*.json"]
    assert len(protected.problems(changed, patterns, frozenset())) == 2
    assert [line.split(":")[0] for line in protected.problems(changed, patterns, frozenset({"tests/rules/a.json"}))] == [
        "tests/rules/b.json"
    ]
    assert protected.problems(changed, patterns, frozenset({"tests/rules/*.json"}))


def test_unknown_change_set_fails_rather_than_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    assert protected.base_of(root) is None
    assert protected.main(["--repo", str(root)]) == 2


def test_counting_skips_blanks_comments_and_docstrings_and_counts_a_call_by_its_lines() -> None:
    text = '"""doc\nmore"""\n\n# c\nx = 1\n\ndef f():\n    """d"""\n    return (1,\n            2)\n'
    assert size.measure(text) == (4, {"f": 3})
    decorated = "import x\n\n@x.d\ndef f():\n    def g():\n        return 1\n    return g()\n"
    assert size.measure(decorated) == (6, {"f": 5, "f.g": 2})


def test_planted_over_cap_files_and_functions_are_named(tmp_path: Path) -> None:
    limits = {"code-file": 400, "test-file": 800, "function": 80}
    files = {"tools/big.py": "x = 1\n" * 401, "tests/test_big.py": "x = 1\n" * 801, "tools/fn.py": "def f():\n" + "    x = 1\n" * 80}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(exist_ok=True)
        (tmp_path / rel).write_text(text)
    assert size.problems(tmp_path, list(files), limits) == [
        "tools/big.py: 401 source lines > 400",
        "tests/test_big.py: 801 source lines > 800",
        "tools/fn.py:f: 81 source lines > 80",
    ]
    (tmp_path / "tests/test_big.py").write_text("x = 1\n" * 800)
    assert size.problems(tmp_path, ["tests/test_big.py"], limits) == []


@pytest.mark.parametrize("table", ["code-file = 400\nfunction = 80\n", 'code-file = "400"\nfunction = 80\ntest-file = 800\n'])
def test_a_missing_or_mistyped_cap_fails_with_no_default(tmp_path: Path, table: str) -> None:
    root = _repo(tmp_path)
    (root / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "0"\n[tool.shelf-size]\n{table}')
    assert size.caps(root)[1]
    assert size.main(["--repo", str(root)]) == 1


@given(st.lists(st.sampled_from(["x = 1", "", "# a comment", "   ", "y = [1,", "    2]"]), max_size=30))
def test_blank_and_comment_lines_never_change_the_count(lines: list[str]) -> None:
    code = ["x = 1", "y = 2", "def f():", "    return 3"]
    noise = "\n".join(line for line in lines if not line.strip() or line.lstrip().startswith("#"))
    plain, noisy = "\n".join(code) + "\n", noise + "\n" + "\n".join(code) + "\n" + noise + "\n"
    assert size.measure(noisy) == size.measure(plain) == (4, {"f": 2})
    assert len(size.source_lines(noisy, ast.parse(noisy))) == 4


@pytest.mark.parametrize("pattern", ["./tests/rules/*.json", "tests//rules/*.json", "src/../tests/rules/*.json"])
def test_a_protected_pattern_spelled_the_long_way_still_protects(pattern: str) -> None:
    assert protected.problems(["tests/rules/a.json"], [pattern], frozenset())


def test_a_protected_edit_already_pushed_to_the_branch_remote_still_fails(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    (root / "tests/rules").mkdir(parents=True)
    (root / "tests/rules/surfaces.json").write_text("{}")
    _with_upstream(root)
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "checkout", "-q", "-b", "feature")
    (root / "tests/rules/surfaces.json").write_text('{"a": 1}')
    _git(root, "commit", "-q", "-am", "weaken")
    _git(root, "branch", "pushed")
    _git(root, "branch", "-q", "--set-upstream-to=pushed")
    assert protected.main(["--repo", str(root)]) == 1


def test_a_revert_of_a_pushed_protected_edit_is_still_a_change(tmp_path: Path) -> None:
    root = _repo(tmp_path, DECLARED)
    (root / "tests/rules").mkdir(parents=True)
    (root / "tests/rules/surfaces.json").write_text("{}")
    _with_upstream(root)
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "checkout", "-q", "-b", "feature")
    (root / "tests/rules/surfaces.json").write_text('{"a": 1}')
    _git(root, "commit", "-q", "-am", "pushed edit")
    _git(root, "branch", "pushed")
    _git(root, "branch", "-q", "--set-upstream-to=pushed")
    (root / "tests/rules/surfaces.json").write_text("{}")
    assert protected.main(["--repo", str(root)]) == 1


def test_a_default_branch_alone_does_not_stand_in_for_the_missing_upstream(tmp_path: Path) -> None:
    root = _with_upstream(_repo(tmp_path, DECLARED))
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "branch", "-q", "--unset-upstream")
    assert protected.main(["--repo", str(root)]) == 2
