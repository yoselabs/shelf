from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from coverage import Coverage

if TYPE_CHECKING:
    from collections.abc import Generator


class WorkerCoverage:
    def __init__(self, coverage: Coverage) -> None:
        self.coverage = coverage

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_unconfigure(self) -> Generator[None, object, None]:
        yield
        self.coverage.stop()
        self.coverage.save()


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(early_config: pytest.Config) -> None:
    if os.environ.get("COVERAGE_GATE_WORKERS") and os.environ.get("PYTEST_XDIST_WORKER") and Coverage.current() is None:
        coverage = Coverage(data_suffix=True, auto_data=True)
        coverage.start()
        early_config.pluginmanager.register(WorkerCoverage(coverage))
