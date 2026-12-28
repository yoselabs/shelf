from __future__ import annotations

from pathlib import Path

import pytest
from gate_runner_python import affected_packages


@pytest.mark.parametrize(
    ("path", "owner"),
    [
        ("packages/blueprint/tests/test_project_cwd.py", "blueprint"),
        ("packages/any-printable/tests/test_printable.py", "any-printable"),
    ],
)
def test_a_private_package_test_edit_selects_only_its_own_suite(path: str, owner: str) -> None:
    repo = Path(__file__).resolve().parents[1]
    assert (repo / path).is_file()
    assert affected_packages(repo, [path]) == {owner}
