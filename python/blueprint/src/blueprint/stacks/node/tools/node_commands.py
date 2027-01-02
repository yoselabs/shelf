from __future__ import annotations

import re

MODULES = "node_modules"
EXEC = ("pnpm", "exec")
INSTALL = ("pnpm", "install", "--frozen-lockfile")
LOCK_ONLY = ("pnpm", "install", "--lockfile-only")
BUILD = ("pnpm", "run", "build")

LANGUAGE = "node"
FOLDER = "typescript"
PROJECT = "package.json"
LOCKFILE = "pnpm-lock.yaml"
BUILD_CONFIG = r"vite\.config\.(?:[cm]?[jt]s)$"
FILTER = ("pnpm", "--filter")
BUNDLE = ("exec", "vite", "build", "--outDir")
WORKSPACE = "pnpm-workspace.yaml"
_YAML_ITEM = re.compile(r"""^\s+-\s+['"]?([^'"#\s]+)['"]?\s*(?:#.*)?$""")


def workspace_patterns(text: str) -> list[str] | None:
    found: list[str] | None = None
    inside = False
    for line in text.splitlines():
        if re.match(r"^packages\s*:", line):
            found = []
            inside = True
            value = line.partition(":")[2].strip()
            if value.startswith("[") and "]" in value:
                found.extend(item.strip().strip("'\"") for item in value[1 : value.index("]")].split(",") if item.strip().strip("'\""))
                inside = False
        elif inside and line.strip() and not line.startswith((" ", "\t", "#")):
            inside = False
        elif inside and found is not None and (m := _YAML_ITEM.match(line)):
            found.append(m.group(1))
    return found
