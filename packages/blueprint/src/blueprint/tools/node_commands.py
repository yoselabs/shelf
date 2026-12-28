from __future__ import annotations

MODULES = "node_modules"
EXEC = ("pnpm", "exec")
INSTALL = ("pnpm", "install", "--frozen-lockfile")
LOCK_ONLY = ("pnpm", "install", "--lockfile-only")
BUILD = ("pnpm", "run", "build")

LANGUAGE = "node"
FOLDER = "typescript"
PROJECT = "package.json"
WORKSPACE = "pnpm-workspace.yaml"
