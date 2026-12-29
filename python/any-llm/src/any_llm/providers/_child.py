from __future__ import annotations

from typing import TYPE_CHECKING

from child_env import NotFound, find

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

NETWORK_ENV = (
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "NODE_EXTRA_CA_CERTS",
)

CLAUDE_ENV = (
    *NETWORK_ENV,
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CONFIG_DIR",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)

CODEX_ENV = (*NETWORK_ENV, "CODEX_HOME")


def program(name: str, env: Mapping[str, str]) -> Path | None:
    try:
        return find(name, env).path
    except NotFound:
        return None
