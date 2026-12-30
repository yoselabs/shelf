from __future__ import annotations

import configparser
from typing import TYPE_CHECKING, Protocol

from blueprint.tools.importlinter import read_config

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path


class _Context(Protocol):
    def py_folder(self) -> str: ...

    def read(self, rel: str) -> str | None: ...

    def toml(self, rel: str) -> dict[str, object]: ...

    def path(self, rel: str) -> Path: ...

    def run(self, *argv: str, timeout: float) -> subprocess.CompletedProcess[str] | None: ...


_NODE_RULES = """
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

async function rules(path, seen = new Set()) {
  if (seen.has(path)) throw new Error('cyclic preset extension');
  const branch = new Set([...seen, path]);
  const config = path.endsWith('.json') ? createRequire(path)(path)
    : (await import(pathToFileURL(path).href)).default;
  if (!config || typeof config !== 'object') throw new Error('config is not an object');
  const inherited = config.extends ?? [];
  const presets = typeof inherited === 'string' ? [inherited] : inherited;
  if (!Array.isArray(presets)) throw new Error('extends is not a list or string');
  const found = new Map();
  function add(rule) {
    const key = rule.name || Symbol();
    found.set(key, { ...found.get(key), ...rule });
  }
  for (const preset of presets.toReversed()) {
    const target = createRequire(path).resolve(preset);
    for (const rule of await rules(target, branch)) add(rule);
  }
  if (config.forbidden !== undefined && !Array.isArray(config.forbidden)) {
    throw new Error('forbidden is not a list');
  }
  for (const rule of config.forbidden ?? []) add(rule);
  return [...found.values()];
}

const found = await rules(process.argv[1]);
const object = value => value && typeof value === 'object' && !Array.isArray(value);
const restricts = found.some(rule => rule.severity === 'error' && object(rule.from) && object(rule.to));
process.stdout.write(restricts ? 'restricted' : 'empty');
"""


def missing_restriction(ctx: _Context, stack: str, root: str) -> str:
    if stack == "python-uv":
        folder = ctx.py_folder()
        prefix = "" if folder == "." else f"{folder}/"
        try:
            config = read_config(ctx.read, ctx.toml, prefix)
        except configparser.Error as error:
            return f"import-linter cannot read its contracts: {error}"
        if config is None or not config.restricts:
            return "no import-linter contract declares an import restriction (zero usable contracts enforce no edges)"
    if stack in {"node", "node-tooling"}:
        prefix = "" if root == "." else f"{root}/"
        path = next(
            (
                f"{prefix}.dependency-cruiser.{ext}"
                for ext in ("cjs", "js", "mjs")
                if ctx.read(f"{prefix}.dependency-cruiser.{ext}") is not None
            ),
            None,
        )
        if path is None:
            return "no dependency-cruiser config declares a forbidden rule"
        done = ctx.run("node", "--input-type=module", "--eval", _NODE_RULES, str(ctx.path(path)), timeout=30)
        if done is None or done.returncode != 0:
            return f"cannot establish dependency-cruiser forbidden rules from {path} and its presets"
        if done.stdout != "restricted":
            return f"{path} and its presets declare no error-level forbidden rule restricting an import"
    return ""
