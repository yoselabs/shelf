"""Pure harness version evidence and advice that respects the readiness pin."""

from any_agent._json import record
from any_agent.pin import parse_version

PI_PIN = "1.8.0"
UPGRADES = {
    "codex": "codex update",
    "claude": "claude update",
    "opencode": "opencode upgrade",
    "pi": f"mise install --force npm:@earendil-works/pi-coding-agent@{PI_PIN}",
}


@record
class HarnessVersion:
    installed: str | None
    latest: str | None
    behind: bool
    upgrade: str | None
    pinned: str | None = None


def harness_version(kind: str, installed: str | None, latest: str | None) -> HarnessVersion:
    """Compare unpinned releases numerically. Pinned harnesses retain latest as evidence, never an upgrade target.

    A pinned harness always reports behind=False; installed != pinned is drift, which readiness rejects.
    Unknown or prerelease evidence cannot assert behind.
    """
    pinned = PI_PIN if kind == "pi" else None
    latest = latest if latest and parse_version(latest) == latest else None
    known = installed is not None and parse_version(installed) == installed
    behind = bool(not pinned and known and latest and tuple(map(int, installed.split("."))) < tuple(map(int, latest.split("."))))
    return HarnessVersion(installed=installed, latest=latest, behind=behind, upgrade=UPGRADES.get(kind), pinned=pinned)
