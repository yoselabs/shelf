from __future__ import annotations

import os
from typing import TYPE_CHECKING

from blueprint.concerns.python.pytest_temp import advice

if TYPE_CHECKING:
    from _pytest.terminal import TerminalReporter

pytest_plugins = ["gate_runner_python.cli_budget"]


def pytest_terminal_summary(terminalreporter: TerminalReporter) -> None:
    reports = terminalreporter.stats.get("passed", []) + terminalreporter.stats.get("failed", [])
    over = any(
        "over its time budget" in str(report.longrepr) or any(k == "cpu_budget_warning" for k, _ in report.user_properties)
        for report in reports
    )
    if over and (hint := advice(os.environ)):
        terminalreporter.write_line(f"Also: {hint}: pytest's session-start prune of it is slow.", yellow=True)
