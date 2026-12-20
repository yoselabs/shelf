"""The fake the apply tests install on `run_process` leaves no trace: a test's own stub of it undoes with it, in whatever order."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import upgrade_steps

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from blueprint.testing import Repo


def test_a_test_stubbing_run_process_after_the_fake_leaves_the_real_one_behind(repo: Repo) -> None:
    real = upgrade_steps.run_process
    patch = pytest.MonkeyPatch()
    fake_the_cli_tools(repo, patch)
    patch.setattr(upgrade_steps, "run_process", lambda *_args, **_kwargs: None)  # what a test does with its own `monkeypatch`
    patch.undo()
    assert upgrade_steps.run_process is real
