"""Pure harness version evidence; a newer release is advice, never a compatibility claim."""

from any_agent._json import record
from any_agent.pin import parse_version

UPGRADES = {"codex": "codex update", "claude": "claude update", "opencode": "opencode upgrade", "pi": "pi update --self"}


@record
class HarnessVersion:
    installed: str | None
    latest: str | None
    behind: bool
    upgrade: str | None


def harness_version(kind: str, installed: str | None, latest: str | None) -> HarnessVersion:
    """Compare exact dotted releases numerically. Unknown or prerelease evidence cannot assert behind."""
    latest = latest if latest and parse_version(latest) == latest else None
    known = installed is not None and parse_version(installed) == installed
    behind = bool(known and latest and tuple(map(int, installed.split("."))) < tuple(map(int, latest.split("."))))
    return HarnessVersion(installed=installed, latest=latest, behind=behind, upgrade=UPGRADES.get(kind))
