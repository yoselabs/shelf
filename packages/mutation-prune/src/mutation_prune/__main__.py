"""`mutation-prune --source src/pkg --domains prune.toml --domain NAME [--full]`."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from child_env import build_env

from mutation_prune.config import PruneConfig, default_state_dir, load_domains
from mutation_prune.pipeline import prune

# What a project's own test run needs beyond child-env's defaults: its virtualenv and uv's settings.
DEFAULT_ALLOW = ("VIRTUAL_ENV", "UV_*", "PYTHON*")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="mutation-prune", description="Prove which unit tests of one domain can be deleted.")
    ap.add_argument("--domain", required=True)
    ap.add_argument("--source", required=True, help="the package folder relative to the root, e.g. src/mypkg")
    ap.add_argument("--domains", type=Path, required=True, help="the domains TOML file")
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="the checkout (default: the working directory)")
    ap.add_argument("--tests-dir", default="tests")
    ap.add_argument("--cache-name", default="mutation-prune", help="folder under the user cache holding this tool's state")
    ap.add_argument("--state-dir", type=Path, help="default: <user cache>/<cache-name>/<checkout>-<hash>")
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--coverage-config", type=Path)
    ap.add_argument("--also-copy", action="append", help="a file or folder (trailing /) mutmut copies; repeatable")
    ap.add_argument(
        "--env-allow", action="append", default=[], help="an extra environment name or prefix* the test children inherit; repeatable"
    )
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument(
        "--full",
        action="store_true",
        help="mutate every line any test covers in the domain and run each mutant against every owned unit test "
        "without -x: lists surviving mutants and the owned tests that catch nothing",
    )
    return ap


def main(argv: list[str] | None = None) -> None:
    a = build_parser().parse_args(argv)
    root = a.root.resolve()
    cache_home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cfg = PruneConfig(
        root=root,
        source=a.source,
        domains=load_domains(a.domains),
        state_dir=a.state_dir or default_state_dir(cache_home, a.cache_name, root),
        env=build_env(os.environ, allow=[*DEFAULT_ALLOW, *a.env_allow]),
        tests_dir=a.tests_dir,
        out_dir=a.out_dir,
        coverage_config=a.coverage_config,
        also_copy=tuple(a.also_copy) if a.also_copy else PruneConfig.also_copy,
        workers=a.workers,
    )
    prune(cfg, a.domain, full=a.full)


if __name__ == "__main__":
    main()
