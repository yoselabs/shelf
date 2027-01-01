from __future__ import annotations

import asyncio
import os
import tempfile
import warnings
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import HealthCheck, settings

if TYPE_CHECKING:
    from collections.abc import Iterator

for _var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
    os.environ.pop(_var, None)

os.environ.pop("GATE_RUNNER_BUSY", None)

for _var in [v for v in os.environ if v == "GIT_CONFIG_COUNT" or v.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
    os.environ.pop(_var, None)

for _var in ("MISE_AUTO_INSTALL", "MISE_EXEC_AUTO_INSTALL", "MISE_NOT_FOUND_AUTO_INSTALL"):
    os.environ[_var] = "false"
os.environ["MISE_OFFLINE"] = "1"
os.environ["MISE_SHIMS_DIR"] = str(Path(tempfile.gettempdir()) / "pytest-mise-shims")

_NOT_TIMED = [HealthCheck.too_slow]
settings.register_profile("default", suppress_health_check=_NOT_TIMED)
settings.register_profile("ci", derandomize=True, suppress_health_check=_NOT_TIMED)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))

pytest_plugins = [
    "pytester",
    "tools.blueprint_fitness.blueprint_fitness",
    "tools.test_budget.test_budget",
    "tools.test_installs.test_installs",
]


@pytest.fixture(autouse=True)
def _isolate_test(_no_real_package_installs: None) -> Iterator[None]:
    with pytest.MonkeyPatch.context() as own:
        own.delenv("GATE_RUNNER_UNJUDGED", raising=False)
        yield
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            return
    if not loop.is_running() and not loop.is_closed():
        loop.close()
