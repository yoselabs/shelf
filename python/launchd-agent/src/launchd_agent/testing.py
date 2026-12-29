from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, override

__all__ = ["REFUSED", "FakeLaunchctl", "LaunchctlCall", "RefusingLaunchctl", "refusing_launchctl_bin"]

REFUSED: Final = "launchctl is not available to tests"


@dataclass
class LaunchctlCall:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class FakeLaunchctl:
    def __init__(self) -> None:
        self.loaded: set[str] = set()
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> LaunchctlCall:
        self.calls.append(cmd)
        sub = cmd[1]
        if sub == "bootstrap":
            self.loaded.add(Path(cmd[3]).stem)
        elif sub == "bootout":
            self.loaded.discard(cmd[2].rsplit("/", 1)[-1])
        elif sub == "print":
            return LaunchctlCall(0 if cmd[2].rsplit("/", 1)[-1] in self.loaded else 1)
        return LaunchctlCall(0)


class RefusingLaunchctl(FakeLaunchctl):
    @override
    def __call__(self, cmd: list[str]) -> LaunchctlCall:
        if cmd[1] == "bootstrap":
            self.calls.append(cmd)
            return LaunchctlCall(5, stderr="Bootstrap failed: 5: Input/output error")
        return super().__call__(cmd)


def refusing_launchctl_bin(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    fake = folder / "launchctl"
    fake.write_text(f'#!/bin/sh\necho "{REFUSED}" >&2\nexit 1\n', encoding="utf-8")
    fake.chmod(0o755)
    return folder
