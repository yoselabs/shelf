"""One module per concern; importing a module registers its checks."""

from __future__ import annotations

import importlib

MODULES = (
    "gate.gate",
    "beads.backlog",
    "beads.hooks",
    "beads.agents",
    "secrets.secrets",
    "secret_scan.secrets_scanner",
    "workflows.workflows",
    "git_hooks.hooks",
    "stacks.stack",
    "layout.layout",
    "layout.root_files",
    "layout.one_config",
    "layout.blueprint_parts",
    "layout.stale_twin",
    "layout.blueprint_toml",
    "layout.exceptions",
    "layout.stray_pyproject",
    "layout.stray_tool_config",
    "layout.structure",
    "python.python_layout",
    "node.node_layout",
    "python.python_pin",
    "python.bdd_rows",
    "python.pytest_temp",
    "python.verifiable",
    "stacks.cli_parse",
    "stacks.hidden_files",
    "stacks.inline_escapes",
    "stacks.comments_banned",
    "shell.shell",
    "uv.uv_tool",
    "uv.locked_parity",
    "tools.banned_rows",
    "release.content",
    "mise.no_ranges",
    "mise.tool_pins",
    "stacks.owners",
    "stacks.shelf_sources",
    "stacks.shelf_renamed_imports",
    "stacks.removed_config_keys",
    "frameworks.framework",
    "dev.fixed_port",
    "dev.proxy_env",
    "dev.loopback",
    "dev.state_ignored",
    "dev.session",
    "agents.agents",
    "agents.allowlist",
)


def load() -> None:
    """Import every concern module, so its checks join the registry."""
    for name in MODULES:
        importlib.import_module(f"{__name__}.{name}")
