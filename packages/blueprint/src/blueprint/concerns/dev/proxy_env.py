"""`dev.proxy-from-env`: a Vite config that proxies takes each target from the session (`process.env.DEV_<NAME>_URL`).

The session hands a frontend the url of the backend it started (`needs` in `.config/dev.toml`); a literal target points every worktree's
frontend at one backend.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.concerns.dev import surfaces, verdict
from blueprint.model import Finding, check, not_applicable

if TYPE_CHECKING:
    from blueprint.model import Context

ID = "dev.proxy-from-env"
_PROXY = re.compile(r"\bproxy\s*:")
_TARGET = re.compile(r"\btarget\s*:")
_FROM_SESSION = re.compile(r"process\.env\.DEV_[A-Z0-9_]+_URL")


@check(ID, "a Vite config that has `server.proxy` takes every target from `process.env.DEV_<NAME>_URL`", layer="stack")
def judge(ctx: Context) -> Finding:
    """Read each Vite config with a `proxy` key; a `target` line without the session variable, or a proxy with no target line, is red."""
    configs = surfaces.vite_configs(ctx)
    hits: list[surfaces.Hit] = []
    proxied = 0
    for path in configs:
        lines = surfaces.file_lines(ctx, path)
        proxy = [h for h in lines if _PROXY.search(h.text)]
        if not proxy:
            continue
        proxied += 1
        targets = [h for h in lines if _TARGET.search(h.text)]
        hits += [h for h in targets if not _FROM_SESSION.search(h.text)] or ([] if targets else proxy[:1])
    if not proxied:
        return not_applicable("no vite.config.* with a `proxy` key")
    return verdict.judged(
        verdict.unexcused(ctx, ID, hits),
        ok=f"{proxied} Vite config(s) with a proxy: every target from process.env.DEV_<NAME>_URL",
        problem="a proxy target not taken from `process.env.DEV_<NAME>_URL`",
        fix="write each proxy `target` as `process.env.DEV_<NAME>_URL` (the url of the service this one `needs` in .config/dev.toml)",
    )
