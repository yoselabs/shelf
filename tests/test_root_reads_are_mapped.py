"""The `reads` map in `[tool.gate-runner.python]` (root file -> packages whose tests read it) must hold what the tests say.

A mapped root file selects only its readers; a test naming a mapped file that its package is not mapped for would pass unrun the day the
file changes. The scan is static (see `gate_runner_python.reads_audit` for what it cannot see).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner_python import reads_audit

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.slow(
    budget=60,
    reason="a static scan of every test file in the repo: 16 s alone, 22 to 26 s under a loaded gate; a smaller scan proves nothing",
)
def test_no_test_names_a_mapped_root_file_its_package_is_not_mapped_for() -> None:
    assert reads_audit.audit(ROOT) == []


@pytest.mark.slow(budget=60, reason="a static scan of every repo test's input paths: 24 s under a loaded gate")
def test_every_repo_test_is_keyed_for_what_it_names() -> None:
    assert reads_audit.audit_repo_tests(ROOT) == []
