from __future__ import annotations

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
