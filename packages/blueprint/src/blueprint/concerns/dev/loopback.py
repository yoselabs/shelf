"""`dev.loopback-only`: no dev surface listens beyond loopback: no `0.0.0.0`, no bare `--host`, no `host: true`.

A dev server on every interface is reachable from the network with the developer's session, files and seeded data. The session binds
`127.0.0.1` for each service it starts, and a command must not widen that.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint.concerns.dev import surfaces, verdict
from blueprint.model import Finding, check, not_applicable

if TYPE_CHECKING:
    from blueprint.model import Context

ID = "dev.loopback-only"
_WILDCARD = re.compile(r"0\.0\.0\.0|\bhost\s*:\s*true\b|--host=(?:0\.0\.0\.0|true)\b|--host\b[\"']?\s*[,= ]\s*[\"']?(?:true|::)\b")
_WORDS = re.compile(r"[^\s,\[\]\"']+")


def _bare_host(text: str) -> bool:
    """A `--host` flag with no value: the last word, or followed by another flag."""
    words = _WORDS.findall(text)
    return any(word == "--host" and (i + 1 == len(words) or words[i + 1].startswith("-")) for i, word in enumerate(words))


@check(ID, "no dev surface listens beyond loopback: no `0.0.0.0`, no bare `--host`, no `host: true`", layer="stack")
def judge(ctx: Context) -> Finding:
    """Judge the lines of every dev surface."""
    if not surfaces.present(ctx):
        return not_applicable("no dev surface: no .config/dev.toml and no vite.config.*")
    hits = [h for h in surfaces.lines(ctx) if _WILDCARD.search(h.text) or _bare_host(h.text)]
    return verdict.judged(
        verdict.unexcused(ctx, ID, hits),
        ok="no dev surface listens beyond loopback",
        problem="a dev surface listens beyond loopback",
        fix=(
            "bind `127.0.0.1`: `--host 127.0.0.1` in a command, `host: '127.0.0.1'` in the Vite config; "
            "never `0.0.0.0`, a bare `--host` or `host: true`"
        ),
    )
