from __future__ import annotations

import enum
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from child_env import NotFound, find

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = ["KNOWN_CLIENTS", "ClientState", "ClientStatus", "McpClient", "client_statuses", "configured_servers"]


class ClientState(enum.StrEnum):
    connected = "connected"
    not_connected = "not_connected"
    not_installed = "not_installed"


@dataclass(frozen=True)
class McpClient:
    name: str
    config: str
    servers_key: str
    program: str | None = None
    install_dir: str | None = None
    app: str | None = None
    config_dir_env: str | None = None


@dataclass(frozen=True)
class ClientStatus:
    name: str
    state: ClientState


KNOWN_CLIENTS: tuple[McpClient, ...] = (
    McpClient("Claude Code", config=".claude.json", servers_key="mcpServers", program="claude", install_dir=".local/bin"),
    McpClient(
        "Claude Desktop",
        config="Library/Application Support/Claude/claude_desktop_config.json",
        servers_key="mcpServers",
        app="Claude.app",
    ),
    McpClient("OpenCode", config=".config/opencode/opencode.json", servers_key="mcp", program="opencode", install_dir=".opencode/bin"),
    McpClient(
        "Codex",
        config=".codex/config.toml",
        servers_key="mcp_servers",
        program="codex",
        install_dir=".local/bin",
        app="Codex.app",
        config_dir_env="CODEX_HOME",
    ),
)


def configured_servers(client: McpClient, home: Path, *, env: Mapping[str, str] | None = None) -> dict[str, object]:
    override = env.get(client.config_dir_env) if env is not None and client.config_dir_env is not None else None
    path = Path(override) / Path(client.config).name if override else home / client.config
    try:
        content = path.read_text(encoding="utf-8")
        doc: object = tomllib.loads(content) if path.suffix == ".toml" else json.loads(content)
    except (OSError, ValueError):
        return {}
    table = doc.get(client.servers_key) if isinstance(doc, dict) else None
    if not isinstance(table, dict):
        return {}
    return {name: settings for name, settings in table.items() if isinstance(settings, dict) and settings.get("enabled") is not False}


def client_statuses(
    server: str,
    home: Path,
    *,
    env: Mapping[str, str],
    applications: Sequence[Path] | None = None,
    clients: Sequence[McpClient] = KNOWN_CLIENTS,
) -> tuple[ClientStatus, ...]:
    folders = applications if applications is not None else (home / "Applications", Path("/Applications"))

    def on_path(program: str) -> bool:
        try:
            find(program, env)
        except NotFound:
            return False
        return True

    def installed(client: McpClient) -> bool:
        if client.program is not None and (
            on_path(client.program) or (client.install_dir is not None and (home / client.install_dir / client.program).exists())
        ):
            return True
        return client.app is not None and any((folder / client.app).exists() for folder in folders)

    def state(client: McpClient) -> ClientState:
        if not installed(client):
            return ClientState.not_installed
        return ClientState.connected if server in configured_servers(client, home, env=env) else ClientState.not_connected

    return tuple(ClientStatus(client.name, state(client)) for client in clients)
