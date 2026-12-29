from __future__ import annotations

import os
from typing import TYPE_CHECKING

from blueprint.concerns.python.pytest_temp import advice

if TYPE_CHECKING:
    from _pytest.terminal import TerminalReporter

pytest_plugins = ["gate_runner_python.cli_budget"]


def pytest_terminal_summary(terminalreporter: TerminalReporter) -> None:
    over = any("over its time budget" in str(report.longrepr) for report in terminalreporter.stats.get("failed", []))
    if over and (hint := advice(os.environ)):
        terminalreporter.write_line(f"Also: {hint}: pytest's session-start prune of it is slow.", yellow=True)
