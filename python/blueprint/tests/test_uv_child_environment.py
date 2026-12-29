from __future__ import annotations

import pytest

from blueprint import upgrade_steps


@pytest.mark.parametrize("name", ["UV_NO_GITHUB_FAST_PATH", "MISE_TRUSTED_CONFIG_PATHS"])
def test_a_per_run_switch_reaches_the_uv_child(name: str) -> None:
    assert upgrade_steps.process_environment({name: "1", "SECRET": "no"}) == {name: "1"}
