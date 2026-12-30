from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from blueprint.tally import Row
    from blueprint.testing import Repo

ROW = "gate.no-audit-leftovers"


def _row(repo: Repo) -> Row:
    return {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}[ROW]


def test_a_tracked_baseline_fails(repo: Repo) -> None:
    repo.write("docs/blueprint/checkpoints.txt", "gate.ci@1\n")
    repo.commit()
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "docs/blueprint/checkpoints.txt" in row.evidence
    assert "git rm" in row.remediation


def test_only_a_leftover_missing_from_the_working_tree_counts_as_gone(repo: Repo) -> None:
    repo.write("docs/blueprint/checkpoints.txt", "gate.ci@1\n")
    repo.write("docs/blueprint/README.md", "# Blueprint\n")
    repo.commit()
    (repo.root / "docs/blueprint/README.md").unlink()
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "docs/blueprint/checkpoints.txt" in row.evidence
    assert "README.md" not in row.evidence
    (repo.root / "docs/blueprint/checkpoints.txt").unlink()
    assert _row(repo).verdict is Verdict.PASSING


def test_tracked_narrative_reports_fail(repo: Repo) -> None:
    repo.write("docs/blueprint/README.md", "# Blueprint\n\nWritten by `blueprint check --write`\n")
    repo.write("docs/blueprint/gate.md", "# Blueprint: gate (Generic)\n")
    repo.commit()
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "docs/blueprint/README.md" in row.evidence
    assert "docs/blueprint/gate.md" in row.evidence


def test_the_state_file_and_hand_written_notes_are_not_leftovers(repo: Repo) -> None:
    repo.write("docs/blueprint/blueprint.toml", "")
    repo.write("docs/blueprint/gate-inputs.toml", "")
    repo.write("docs/blueprint/notes.md", "Why we waive the thing.\n")
    repo.commit()
    assert _row(repo).verdict is Verdict.PASSING


def test_cleanup_preserves_an_unreadable_report_and_explains_why(repo: Repo) -> None:
    repo.write("docs/blueprint/README.md", "# Blueprint\n")
    repo.commit()
    path = repo.root / "docs/blueprint/README.md"
    path.write_bytes(b"\xff")
    done = run_cli(["gate", "clean-reports", "--repo", str(repo.root)])
    assert done.returncode == 0
    assert "README.md: cannot identify report; preserving file" in done.stderr
    assert "utf-8" in done.stderr
    assert path.read_bytes() == b"\xff"


def test_a_consumer_note_titled_blueprint_something_is_not_a_report(repo: Repo) -> None:
    repo.write("docs/blueprint/feedback.md", "# Blueprint onboarding feedback\n")
    repo.commit()
    assert _row(repo).verdict is Verdict.PASSING


def test_an_untracked_ignored_file_is_not_a_leftover(repo: Repo) -> None:
    repo.write(".gitignore", "docs/blueprint/checkpoints.txt\n")
    repo.write("docs/blueprint/checkpoints.txt", "x@1\n")
    repo.commit()
    assert _row(repo).verdict is Verdict.PASSING


def test_clean_reports_removes_exactly_the_leftovers_and_says_so(repo: Repo) -> None:
    repo.write("docs/blueprint/checkpoints.txt", "gate.ci@1\n")
    repo.write("docs/blueprint/README.md", "# Blueprint\n")
    repo.write("docs/blueprint/notes.md", "keep me\n")
    repo.write("docs/blueprint/blueprint.toml", "")
    repo.commit()
    done = run_cli(["gate", "clean-reports", "--repo", str(repo.root)])
    assert done.returncode == 0
    assert "git rm docs/blueprint/checkpoints.txt" in done.stdout
    assert "git rm docs/blueprint/README.md" in done.stdout
    assert not (repo.root / "docs/blueprint/checkpoints.txt").exists()
    assert (repo.root / "docs/blueprint/notes.md").exists()
    assert (repo.root / "docs/blueprint/blueprint.toml").exists()
    repo.git("commit", "-qm", "clean", "--no-verify")
    assert _row(repo).verdict is Verdict.PASSING
    again = run_cli(["gate", "clean-reports", "--repo", str(repo.root)])
    assert again.returncode == 0
    assert "nothing to remove" in again.stdout
