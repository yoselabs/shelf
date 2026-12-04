"""The glossary term tables (check and extract) and the docs inventory check, through the public functions and the CLI."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import pytest
from any_knowledge import docs_index, glossary, term_table
from any_knowledge.cli import main
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from pathlib import Path

TABLE = "| Term | Meaning | Example / distinction |\n|---|---|---|\n| task | Work to accomplish. | Example. |\n"


def _glossary(repo: Path, text: str, name: str = "docs/glossary.md") -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")


def test_extract_keeps_meanings_not_examples_and_follows_the_source() -> None:
    first = glossary.extract(TABLE)
    assert "task: Work to accomplish." in first and "Example." not in first
    assert glossary.extract(TABLE.replace("Example.", "Another.")) == first
    assert glossary.extract(TABLE.replace("Work to accomplish.", "Changed.")) != first


def test_extract_skips_an_oversized_row_and_keeps_pipes_inside_code_and_escapes() -> None:
    text = TABLE + "| huge | " + "é" * 2000 + " | x |\n| pipe | Use `x|y` and a\\|b, or ``a`|b``. | x |\n"
    text += "\n| Command | Result |\n|---|---|\n| ignored | ignored |\n"
    out = glossary.extract(text)
    assert "huge:" not in out and "pipe: Use `x|y` and a\\|b, or ``a`|b``." in out
    assert "ignored" not in out and len(out.encode()) <= glossary.DEFAULT_BUDGET


def test_extract_orders_priority_then_file_order_then_the_last_heading_and_ends_with_the_note() -> None:
    text = "## Core\n\n" + TABLE + "| zed | Z. | x |\n| alpha | A. | x |\n\n## Detail\n\n" + TABLE.replace("task", "built")
    out = glossary.extract(text, priority=("alpha",), last_heading="Detail", note="Consult the glossary.")
    names = [line.split(":")[0] for line in out.splitlines()[1:-2]]
    assert names == ["alpha", "task", "zed", "built"]
    assert out.endswith("\nConsult the glossary.\n")


def test_extract_under_a_small_budget_drops_the_late_rows() -> None:
    out = glossary.extract(TABLE + "| other | " + "w" * 100 + " | x |\n", budget=len(glossary.HEADING) + 40)
    assert "task:" in out and "other:" not in out


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("not a table", "No glossary term tables"),
        (TABLE.replace("|---|---|---|", "|---|bad|---|"), "separator"),
        (TABLE + "| missing | column |\n", "row"),
        (TABLE + "| blank |  | x |\n", "no meaning"),
        ("| Term | Meaning |\n|---|---|\n", "no rows"),
    ],
)
def test_extract_explains_a_bad_glossary(text: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        glossary.extract(text)


def test_extract_with_nothing_fitting_fails() -> None:
    with pytest.raises(ValueError, match="fits"):
        glossary.extract(TABLE, budget=10)


def test_cells_split_outside_code_only() -> None:
    assert term_table.cells("| a | `b|c` | d\\|e |") == ("a", "`b|c`", "d\\|e")


def test_check_rejects_a_term_defined_twice_across_tables_ignoring_case(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _glossary(tmp_path, TABLE + "\n## More\n\n" + TABLE.replace("task", "Task"))
    assert main(["check", "--repo", str(tmp_path), "--glossary"]) == 1
    assert "docs/glossary.md: term 'task' is defined 2 times" in capsys.readouterr().err


def test_check_rejects_a_malformed_term_table(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _glossary(tmp_path, TABLE + "| missing | column |\n")
    assert main(["check", "--repo", str(tmp_path), "--glossary"]) == 1
    assert "malformed row" in capsys.readouterr().err


def test_check_accepts_either_glossary_file_and_a_context_without_tables(tmp_path: Path) -> None:
    assert main(["check", "--repo", str(tmp_path), "--glossary"]) == 1
    _glossary(tmp_path, "# Context\n\nprose only\n", "CONTEXT.md")
    assert main(["check", "--repo", str(tmp_path), "--glossary"]) == 0
    (tmp_path / "CONTEXT.md").unlink()
    _glossary(tmp_path, TABLE)
    assert main(["check", "--repo", str(tmp_path), "--glossary"]) == 0


def test_glossary_is_not_judged_unless_asked(tmp_path: Path) -> None:
    _glossary(tmp_path, TABLE + "| missing | column |\n")
    assert main(["check", "--repo", str(tmp_path)]) == 0


def test_extract_verb_prints_the_terms_and_fails_without_a_glossary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["extract", "--repo", str(tmp_path)]) == 1
    _glossary(tmp_path, TABLE + "| beta | B. | x |\n")
    assert main(["extract", "--repo", str(tmp_path), "--priority", "beta"]) == 0
    out = capsys.readouterr().out
    assert out.index("beta: B.") < out.index("task: Work")


INDEX = """# Design index

| Path | Purpose | Scope / status |
|---|---|---|
| [INDEX.md](INDEX.md) | The inventory | built: navigation |
| [a/plan.md](a/plan.md) | A plan | design |
| [b.md](b.md) | A review | evidence: dated |
"""


def _docs(repo: Path, index: str = INDEX) -> Path:
    root = repo / "docs/design"
    (root / "a").mkdir(parents=True)
    for name in ("a/plan.md", "b.md"):
        (root / name).write_text("x\n")
    (root / "INDEX.md").write_text(index)
    return repo


def test_a_complete_inventory_passes(tmp_path: Path) -> None:
    assert docs_index.problems(_docs(tmp_path), "docs/design") == []
    assert main(["check", "--repo", str(tmp_path), "--docs", "docs/design"]) == 0


def test_a_folder_that_does_not_exist_is_not_judged(tmp_path: Path) -> None:
    assert docs_index.problems(tmp_path, "docs/design") == []


def test_an_orphan_file_and_a_row_without_a_file_are_named(tmp_path: Path) -> None:
    repo = _docs(tmp_path)
    (repo / "docs/design/c.md").write_text("x\n")
    (repo / "docs/design/b.md").unlink()
    assert docs_index.problems(repo, "docs/design") == [
        "docs/design/INDEX.md: c.md has no row",
        "docs/design/INDEX.md: row for b.md but no such file",
    ]


def test_a_missing_index_is_a_problem(tmp_path: Path) -> None:
    repo = _docs(tmp_path)
    (repo / "docs/design/INDEX.md").unlink()
    assert docs_index.problems(repo, "docs/design") == ["no docs/design/INDEX.md"]


def test_a_duplicate_row_an_unsorted_table_and_an_unknown_class_are_named(tmp_path: Path) -> None:
    repo = _docs(tmp_path, INDEX + "| [a/plan.md](a/plan.md) | Again | design |\n")
    found = docs_index.problems(repo, "docs/design")
    assert "docs/design/INDEX.md: a/plan.md is listed twice" in found
    assert "docs/design/INDEX.md: rows are not sorted by path" in found
    repo2 = tmp_path / "other"
    repo2.mkdir()
    _docs(repo2, INDEX.replace("| design", "| proposal"))
    assert docs_index.problems(repo2, "docs/design") == [
        "docs/design/INDEX.md: a/plan.md has class 'proposal', not one of built, design, evidence"
    ]


def test_a_row_that_is_not_a_link_is_named(tmp_path: Path) -> None:
    repo = _docs(tmp_path, INDEX.replace("[b.md](b.md)", "b.md"))
    found = docs_index.problems(repo, "docs/design")
    assert "docs/design/INDEX.md: row 'b.md' is not a [path](path) link" in found
    assert "docs/design/INDEX.md: b.md has no row" in found


def test_class_punctuation_after_the_word_is_tolerated_and_classes_are_a_parameter(tmp_path: Path) -> None:
    repo = _docs(tmp_path, INDEX.replace("| design", "| built, mixed").replace("| evidence: dated", "| Evidence"))
    assert docs_index.problems(repo, "docs/design") == []
    assert len(docs_index.problems(repo, "docs/design", classes=("built",))) == 1


@given(st.text())
def test_cells_never_raise_and_tables_raise_only_their_own_error(text: str) -> None:
    term_table.cells(text)
    with contextlib.suppress(term_table.TableError):
        term_table.tables(text, ("Term", "Meaning"))
