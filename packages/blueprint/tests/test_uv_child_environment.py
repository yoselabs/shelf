"""The engine's uv children keep the operator's per-run switches (shelf-nbmm.221.32).

Both change what `uv lock`, `uv sync` and the pinned render do: without `UV_NO_GITHUB_FAST_PATH`, uv asks GitHub's API for a tag's
commit and never reads a git `insteadOf` redirect; without `MISE_TRUSTED_CONFIG_PATHS`, every mise shim in a trusted-for-this-run
checkout refuses.
"""

from __future__ import annotations

import pytest
from blueprint import upgrade_steps


@pytest.mark.parametrize("name", ["UV_NO_GITHUB_FAST_PATH", "MISE_TRUSTED_CONFIG_PATHS"])
def test_a_per_run_switch_reaches_the_uv_child(name: str) -> None:
    assert upgrade_steps.process_environment({name: "1", "SECRET": "no"}) == {name: "1"}
