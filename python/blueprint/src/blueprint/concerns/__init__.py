from __future__ import annotations

import importlib

from blueprint.stacks.node import metadata as node_concerns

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
    "stacks.part_obligations",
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
    "layout.sample_data",
    "python.python_layout",
    node_concerns.LAYOUT_MODULE,
    "python.python_pin",
    "python.bdd_rows",
    "python.pytest_temp",
    "python.verifiable",
    "stacks.cli_parse",
    "stacks.image_updates",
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
    node_concerns.PROXY_MODULE,
    "dev.loopback",
    "dev.state_ignored",
    "dev.session",
    "agents.agents",
    "agents.allowlist",
    "agents.gate_allowlist",
)


def load() -> None:
    for name in MODULES:
        importlib.import_module(name if name.startswith("blueprint.") else f"{__name__}.{name}")
