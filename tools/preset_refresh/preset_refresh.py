#!/usr/bin/env python3
"""Rewrite the packaged linter preset (blueprint's preset.toml) from this repo's own pyproject.toml and uv.lock. Shelf-only: not shipped."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from blueprint import preset

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.workspace import package_path

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    target = package_path(ROOT, "blueprint") / "src/blueprint/preset.toml"
    target.write_text(preset.render(preset.snapshot(ROOT)))
    print(f"wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
