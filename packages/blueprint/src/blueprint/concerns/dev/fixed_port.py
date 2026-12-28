from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.concerns.dev import surfaces, verdict
from blueprint.model import Finding, check, not_applicable

if TYPE_CHECKING:
    from blueprint.model import Context

ID = "dev.no-fixed-port"
_PORT_FLAG = re.compile(r"--port\b[\"']?\s*[,= ]\s*[\"']?\d+")
_PORT_OPTION = re.compile(r"\bport\s*:\s*\d+")
_LOCALHOST = re.compile(r"\blocalhost\b")
_LOOPBACK_URL = re.compile(r"https?://127\.0\.0\.1:\d+")
_SOURCE_URL = r"https?://(localhost|127\.0\.0\.1):[0-9]+"


def _literal(hit: surfaces.Hit) -> bool:
    return any(p.search(hit.text) for p in (_PORT_FLAG, _PORT_OPTION, _LOCALHOST, _LOOPBACK_URL))


@check(
    ID,
    "no dev surface (service command, Vite config, dev recipe or script, frontend source) writes a literal port or `localhost`",
    layer="stack",
)
def judge(ctx: Context) -> Finding:
    if ctx.profile.kind == "library":
        return not_applicable("a library does not require a server session")
    if not surfaces.present(ctx):
        return not_applicable("no dev surface: no .config/dev.toml and no vite.config.*")
    hits = [h for h in surfaces.lines(ctx) if _literal(h)] + surfaces.source_urls(ctx, _SOURCE_URL)
    return verdict.judged(
        verdict.unexcused(ctx, ID, hits),
        ok="no literal port or localhost in a dev surface",
        problem="a literal port or `localhost` in a dev surface, so a second worktree collides with the first",
        fix=(
            "let the session hand the port over: a service command takes `{port}` (or `{fd}`), the Vite server reads the port the command "
            "passes (`--port {port} --strictPort`), a url a service needs comes from `DEV_<NAME>_URL`, and the frontend calls relative "
            "paths; spell a loopback address `127.0.0.1`, never `localhost`"
        ),
    )
