import enum
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import child_env
from child_env import NotFound

from any_agent.errors import AnyAgentError

BASE_ALLOW: tuple[str, ...] = (
    *child_env.DEFAULT_INHERIT,
    "LANGUAGE",
    "CODEX_HOME",
    *child_env.NETWORK_NAMES,
    "UV_NATIVE_TLS",
)
LOGINS = {"codex": "auth.json"}


class CredentialReason(enum.StrEnum):
    PATH = "path"
    EXECUTABLE = "executable"
    HOME = "home"
    AUTH = "auth"


class CredentialsUnavailableError(AnyAgentError):
    def __init__(self, reason: str, explanation: str) -> None:
        super().__init__(explanation)
        if not explanation.strip():
            msg = "a credential failure needs an explanation"
            raise ValueError(msg)
        self.reason = CredentialReason(reason)


@dataclass(frozen=True)
class Located:
    exe: str
    env: dict[str, str]


def locate(
    kind: str,
    environ: Mapping[str, str],
    *,
    allow: Iterable[str] = (),
    exists: Callable[[Path], bool] = Path.is_file,
) -> Located:
    if not environ.get("PATH"):
        msg = "The agent executable needs PATH."
        raise CredentialsUnavailableError(CredentialReason.PATH, msg)
    try:
        found = child_env.find(kind, environ)
    except NotFound as x:
        msg = f"The selected agent executable ({kind}) is not on PATH."
        raise CredentialsUnavailableError(CredentialReason.EXECUTABLE, msg) from x
    if kind in LOGINS:
        _require_login(kind, environ, exists)
    return Located(str(found.path.absolute()), child_env.allow(child_env.without_venv(environ), (*BASE_ALLOW, *allow)))


def _require_login(kind: str, environ: Mapping[str, str], exists: Callable[[Path], bool]) -> None:
    if environ.get("CODEX_HOME"):
        home = Path(environ["CODEX_HOME"])
    elif environ.get("HOME"):
        home = Path(environ["HOME"]) / f".{kind}"
    else:
        msg = f"{kind} needs HOME or CODEX_HOME for its file login."
        raise CredentialsUnavailableError(CredentialReason.HOME, msg)
    if not exists(home / LOGINS[kind]):
        msg = f"{kind} needs its local file login ({LOGINS[kind]})."
        raise CredentialsUnavailableError(CredentialReason.AUTH, msg)


__all__ = ["BASE_ALLOW", "CredentialReason", "CredentialsUnavailableError", "Located", "locate"]
