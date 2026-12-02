"""The whole suite once with per-test coverage contexts: which lines each test reaches, cached while tests and source are unchanged."""

from __future__ import annotations

import collections
import json
import sys
from typing import TYPE_CHECKING

from content_digest import digest_bytes

from mutation_prune.config import DEFAULT_COVERAGE_CONFIG
from mutation_prune.runs import junit_passed, log, run_logged
from mutation_prune.selection import Lines, norm

if TYPE_CHECKING:
    from pathlib import Path

    from mutation_prune.config import PruneConfig, Workspace


def tree_hash(root: Path, folders: tuple[str, ...]) -> str:
    parts: list[bytes] = []
    for sub in folders:
        for p in sorted((root / sub).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                parts += [str(p.relative_to(root)).encode(), p.read_bytes()]
    return digest_bytes(b"\0".join(parts), length=16)


def cached_key(d: Path) -> str | None:
    """The key the cached contexts were made under, or None when there are none to reuse."""
    try:
        if not (d / "ctx.json").is_file():
            return None
        return (d / "key").read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def coverage_config(cfg: PruneConfig, ws: Workspace) -> Path:
    if cfg.coverage_config is not None:
        return cfg.coverage_config
    path = ws.ctx / "coverage.toml"
    path.write_text(DEFAULT_COVERAGE_CONFIG, encoding="utf-8")
    return path


def contexts(cfg: PruneConfig, ws: Workspace) -> tuple[dict[str, Lines], dict[str, float]]:
    """Per-test covered lines over the whole suite, and the duration of every test that passed."""
    d = ws.ctx
    d.mkdir(parents=True, exist_ok=True)
    marks = cfg.domains.marks_expr()
    cov_cfg = coverage_config(cfg, ws)
    src_top = cfg.source.split("/", 1)[0]
    key = "|".join([tree_hash(cfg.root, (src_top, cfg.tests_dir)), marks, digest_bytes(cov_cfg.read_bytes(), length=8)])
    if cached_key(d) == key:
        log(f"contexts: cached ({key})")
    else:
        for p in sorted(d.glob(".coverage*")):
            p.unlink()
        cmd = [sys.executable, "-m", "pytest", "-q", "-n", str(cfg.workers), "--dist", "loadgroup"]
        cmd += ["-p", "no:cacheprovider", "-p", "no:randomly"]
        if marks:
            cmd += ["-m", marks]
        cmd += [f"--cov={cfg.package}", f"--cov-config={cov_cfg}", "--cov-context=test", "--cov-report=", f"--junitxml={d / 'junit.xml'}"]
        rc = run_logged(cmd, cfg.root, {**cfg.env, "COVERAGE_FILE": str(d / ".coverage")}, d / "pytest.log", cfg.suite_timeout)
        log(f"contexts: pytest exit {rc}")
        from coverage import CoverageData  # noqa: PLC0415 — the measuring half is only needed on a cold run
        from coverage.data import combine_parallel_data  # noqa: PLC0415

        data = CoverageData(str(d / ".coverage"))
        data.read()
        # A child that outlived pytest-cov's own combine (a grandchild a daemon spawned) saved a
        # file of its own; its lines carry its test's context all the same.
        stragglers = sorted(d.glob(".coverage.*"))
        if stragglers:
            log(f"contexts: combining {len(stragglers)} late child data files")
            combine_parallel_data(data, data_paths=[str(p) for p in stragglers], keep=False)
            data.write()
        by: dict[str, Lines] = collections.defaultdict(set)
        for f in data.measured_files():
            short = f"{cfg.source}/" + f.split(f"{cfg.source}/")[-1]
            for ln, ctxs in (data.contexts_by_lineno(f) or {}).items():
                for c in ctxs:
                    if c:
                        by[norm(c.rsplit("|", 1)[0])].add((short, ln))
        (d / "ctx.json").write_text(json.dumps({k: sorted(v) for k, v in by.items()}), encoding="utf-8")
        (d / "passed.json").write_text(json.dumps(junit_passed(d / "junit.xml", cfg.root)), encoding="utf-8")
        (d / "key").write_text(key, encoding="utf-8")
    raw = json.loads((d / "ctx.json").read_text(encoding="utf-8"))
    return {k: {(f, ln) for f, ln in v} for k, v in raw.items()}, json.loads((d / "passed.json").read_text(encoding="utf-8"))
