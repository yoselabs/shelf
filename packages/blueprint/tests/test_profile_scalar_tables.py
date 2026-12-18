"""A scalar where a manifest table belongs never crashes detection; the table reads as absent."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.profile import detect, load_state

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    "manifest",
    [
        "tool = 1\n",
        "[tool]\nuv = 1\n",
        "project = 1\n",
        '[project]\nname = "x"\ndependencies = 1\n',
        '[project]\nname = "x"\noptional-dependencies = 1\n',
        '[project]\nname = "x"\n[project.optional-dependencies]\nextra = 1\n',
    ],
)
def test_scalar_manifest_tables_are_read_as_absent(repo: Repo, manifest: str) -> None:
    repo.write("pyproject.toml", manifest)
    assert detect(repo.root, load_state(repo.root)).kind == "application"
