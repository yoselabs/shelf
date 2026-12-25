from __future__ import annotations

import os
from typing import TYPE_CHECKING

from child_env.exe import Exe, NotFound, find

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

APP_PREFIXES: tuple[str, ...] = ("CLAUDE_", "ANTHROPIC_", "DELEGATE_", "MCP_", "OTEL_", "CODEX_COMPANION")
APP_NAMES: tuple[str, ...] = (
    "CLAUDECODE",
    "AI_AGENT",
    "API_TIMEOUT_MS",
    "BAGGAGE",
    "DISABLE_MICROCOMPACT",
    "DISABLE_AUTOUPDATER",
    "USE_LOCAL_OAUTH",
    "USE_STAGING_OAUTH",
)
CREDENTIAL_PREFIXES: tuple[str, ...] = ("AWS_", "GH_", "GITHUB_")
CREDENTIAL_NAMES: tuple[str, ...] = ("SSH_AUTH_SOCK",)
CREDENTIAL_MARKERS: tuple[str, ...] = (
    "TOKEN",
    "SECRET",
    "PASSW",
    "CREDENTIAL",
    "API_KEY",
    "APIKEY",
    "ACCESS_KEY",
    "ACCESSKEY",
    "PRIVATE_KEY",
    "PRIVATEKEY",
)
VENV_NAMES: tuple[str, ...] = (
    "VIRTUAL_ENV",
    "VIRTUAL_ENV_PROMPT",
    "PYTHONHOME",
    "__PYVENV_LAUNCHER__",
    "PYTHONEXECUTABLE",
)
NETWORK_NAMES: tuple[str, ...] = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS",
    "CURL_CA_BUNDLE",
)
DEFAULT_INHERIT: tuple[str, ...] = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_*", "TERM", "TMPDIR", "TZ", "XDG_*")


def _matches(name: str, patterns: Iterable[str]) -> bool:
    return any(name.startswith(p[:-1]) if p.endswith("*") else name == p for p in patterns)


def _default_drop(name: str) -> bool:
    upper = name.upper()
    return (
        name.startswith(APP_PREFIXES)
        or name in APP_NAMES
        or upper.startswith(CREDENTIAL_PREFIXES)
        or upper in CREDENTIAL_NAMES
        or any(m in upper for m in CREDENTIAL_MARKERS)
    )


def without_venv(env: Mapping[str, str]) -> dict[str, str]:
    venv = env.get("VIRTUAL_ENV")
    out = {k: v for k, v in env.items() if k not in VENV_NAMES}
    if venv and "PATH" in out:
        bin_dir = os.path.join(venv, "bin")  # noqa: PTH118
        out["PATH"] = os.pathsep.join(p for p in out["PATH"].split(os.pathsep) if p != bin_dir)
    return out


def scrub(
    env: Mapping[str, str],
    *,
    keep: Iterable[str] = (),
    drop: Iterable[str] = (),
) -> dict[str, str]:
    keep_, drop_ = tuple(keep), tuple(drop)
    return {k: v for k, v in env.items() if not _matches(k, drop_) and (_matches(k, keep_) or not _default_drop(k))}


def _pick(env: Mapping[str, str], names: tuple[str, ...], extra: Mapping[str, str] | None) -> dict[str, str]:
    exact = {n for n in names if not n.endswith("*")}
    out = {k: v for k, v in env.items() if k in exact or (_matches(k, names) and not _default_drop(k))}
    return {**out, **(extra or {})}


def allow(
    env: Mapping[str, str],
    names: Iterable[str],
    *,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    return _pick(env, tuple(names), extra)


def build_env(
    env: Mapping[str, str],
    *,
    allow: Iterable[str] = (),
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    return _pick(env, (*DEFAULT_INHERIT, *allow), extra)


__all__ = [
    "APP_NAMES",
    "APP_PREFIXES",
    "CREDENTIAL_MARKERS",
    "CREDENTIAL_NAMES",
    "CREDENTIAL_PREFIXES",
    "DEFAULT_INHERIT",
    "NETWORK_NAMES",
    "VENV_NAMES",
    "Exe",
    "NotFound",
    "allow",
    "build_env",
    "find",
    "scrub",
    "without_venv",
]
