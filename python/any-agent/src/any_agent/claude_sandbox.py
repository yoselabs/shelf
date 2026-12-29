import re
from collections.abc import Callable

from any_agent._json import Json, record

DOMAIN_RE = re.compile(r"(\*\.)?[^\s*/]+")
LISTS = ("allowed_domains", "allow_write", "excluded_commands")
SWITCHES = ("allow_unsandboxed", "fail_if_unavailable")


def _domain(entry: str) -> bool:
    return DOMAIN_RE.fullmatch(entry) is not None


def _write_path(entry: str) -> bool:
    return entry.startswith(("/", "~/")) and entry.strip("/") not in {"", "~"}


def _command(entry: str) -> bool:
    words = entry.split()
    return bool(words) and "*" not in words[0]


VALID: dict[str, Callable[[str], bool]] = {"allowed_domains": _domain, "allow_write": _write_path, "excluded_commands": _command}
SHAPE = {
    "allowed_domains": "hosts such as example.com, *.example.com or example.com:443",
    "allow_write": "paths under / or ~/, never the whole of either",
    "excluded_commands": "patterns that name their command",
}


@record
class ClaudeSandbox:
    allowed_domains: tuple[str, ...] = ()
    allow_write: tuple[str, ...] = ()
    excluded_commands: tuple[str, ...] = ()
    allow_unsandboxed: bool = False
    fail_if_unavailable: bool = True

    def __post_init__(self) -> None:
        for name in SWITCHES:
            if not isinstance(getattr(self, name), bool):
                msg = f"claude sandbox {name} must be a bool"
                raise TypeError(msg)
        for name in LISTS:
            entries: object = getattr(self, name)
            if not isinstance(entries, tuple):
                msg = f"claude sandbox {name} must be a tuple of strings"
                raise TypeError(msg)
            items: tuple[object, ...] = entries
            bad = [e for e in items if not isinstance(e, str) or not VALID[name](e)]
            if bad:
                msg = f"claude sandbox {name} takes {SHAPE[name]}, not {', '.join(map(repr, bad))}"
                raise ValueError(msg)

    def settings(self) -> dict[str, Json]:
        block: dict[str, Json] = {
            "enabled": True,
            "failIfUnavailable": self.fail_if_unavailable,
            "allowUnsandboxedCommands": self.allow_unsandboxed,
            "network": {"allowedDomains": list(self.allowed_domains), "strictAllowlist": True},
        }
        if self.allow_write:
            block["filesystem"] = {"allowWrite": list(self.allow_write)}
        if self.excluded_commands:
            block["excludedCommands"] = list(self.excluded_commands)
        return block
