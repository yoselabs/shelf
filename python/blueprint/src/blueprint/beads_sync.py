from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import hook_config

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.model import Context


def command(repo: Path) -> str:
    block = hook_config.recipe_text(repo).split("id: bd-sync-push", 1)[1]
    return next(line.split("entry:", 1)[1].strip() for line in block.splitlines() if line.strip().startswith("entry:"))


def session_files(ctx: Context) -> dict[str, str]:
    files: dict[str, str] = {}
    for host in ("claude", "codex"):
        target = f".{host}/{'settings' if host == 'claude' else 'hooks'}.json"
        raw = ctx.read(target)
        if raw is None and host == "codex":
            continue
        data = json.loads(raw or "{}")
        hooks = data.setdefault("hooks", {})
        changed = False
        for event in ("SessionStart", "Stop"):
            entries = hooks.setdefault(event, [])
            suffix = " --status" if event == "SessionStart" else ""
            expected = command(ctx.repo) + suffix
            existing = [
                hook
                for entry in entries
                for hook in entry.get("hooks", [])
                if "blueprint task-sync" in hook.get("command", "") or "beads-sync.py" in hook.get("command", "")
            ]
            if existing:
                for hook in existing:
                    if hook["command"] != expected:
                        hook["command"] = expected
                        changed = True
                continue
            entries.append({"hooks": [{"type": "command", "command": expected}]})
            changed = True
        if changed:
            files[target] = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    return files
