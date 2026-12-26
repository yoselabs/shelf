from any_agent._json import record

PI_PIN = "1.10.0"
VERSION_PARTS = 3
UPGRADES = {
    "codex": "codex update",
    "claude": "claude update",
    "opencode": "opencode upgrade",
    "pi": "pi update",
}


def is_version(token: str) -> bool:
    parts = token.split(".")
    return len(parts) >= VERSION_PARTS and all(p.isdigit() for p in parts)


def parse_version(text: str) -> str | None:
    for raw in text.split():
        token = raw.strip("()[],;v")
        if is_version(token):
            return token
    return None


@record
class HarnessVersion:
    installed: str | None
    latest: str | None
    behind: bool
    upgrade: str | None
    pinned: str | None = None


def harness_version(kind: str, installed: str | None, latest: str | None) -> HarnessVersion:
    pinned = PI_PIN if kind == "pi" else None
    latest = latest if latest and parse_version(latest) == latest else None
    known = installed is not None and parse_version(installed) == installed
    behind = bool(not pinned and known and latest and tuple(map(int, installed.split("."))) < tuple(map(int, latest.split("."))))
    return HarnessVersion(installed=installed, latest=latest, behind=behind, upgrade=UPGRADES.get(kind), pinned=pinned)
