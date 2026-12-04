"""The environment of git commands run by an automated driver: no hook, no fsmonitor, no signing, no maintenance, a fixed identity, a
discovery ceiling, and the push bar.

Each function returns the variables to ADD to an environment (``RealRepo(env=...)``, a child's ``env``); none reads ``os.environ``.
Git config entries go through ``GIT_CONFIG_COUNT`` and are appended after any the ambient environment already carries, so command-line
scope wins over every config file (a repository or a person cannot undo them) and an ambient entry is never lost.

``hardened_env`` also stops ``pre-push``: a driver that wants a push hook runs it itself. A signed-commit repository is unsupported.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from git_porcelain.history import Identity

__all__ = ["HARDENED", "PUSH_REFUSED", "appended_config", "hardened_env", "push_barred_env"]

#: Config every automated command runs under. ``--no-verify`` skips only some hooks; ``post-commit``, ``post-index-change`` and
#: ``reference-transaction`` would still run from a hooks path an agent may have written.
HARDENED: Final = (
    ("core.hooksPath", "/dev/null"),
    ("core.fsmonitor", "false"),
    ("commit.gpgSign", "false"),
    ("maintenance.auto", "false"),
)
#: A URL scheme with no remote helper: a push rewritten to it aborts before any network call.
PUSH_REFUSED: Final = "git-porcelain-push-refused://"


def appended_config(ambient: Mapping[str, str], entries: Sequence[tuple[str, str]]) -> dict[str, str]:
    """``GIT_CONFIG_*`` variables that put ``entries`` after the ones ``ambient`` already holds. A ``GIT_CONFIG_COUNT`` that is not a
    non-negative integer raises ``ValueError``: git would refuse it too, and appending after a guess would hide the entries."""
    count = ambient.get("GIT_CONFIG_COUNT") or "0"
    if not count.isascii() or not count.isdigit():
        msg = f"malformed GIT_CONFIG_COUNT: {count!r}"
        raise ValueError(msg)
    n = int(count)
    added = {"GIT_CONFIG_COUNT": str(n + len(entries))}
    for i, (key, value) in enumerate(entries, n):
        added |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
    return added


def hardened_env(ambient: Mapping[str, str], *, identity: Identity | None = None, ceiling: Path | None = None) -> dict[str, str]:
    """The variables to add to ``ambient`` for a driver: ``HARDENED`` config, and when given

    - ``identity``: author and committer of every commit, whatever any config file says (variables beat every config file);
    - ``ceiling``: ``GIT_CEILING_DIRECTORIES`` starting at ``ceiling`` (a checkout's parent, usually), so a missing ``.git`` is
      ``NotARepo`` and not an enclosing repository (a dotfiles repository at the home that holds the checkouts). An ambient list stays.
    """
    env = appended_config(ambient, HARDENED)
    if identity is not None:
        env |= {
            "GIT_AUTHOR_NAME": identity.name,
            "GIT_AUTHOR_EMAIL": identity.email,
            "GIT_COMMITTER_NAME": identity.name,
            "GIT_COMMITTER_EMAIL": identity.email,
        }
    if ceiling is not None:
        kept = ambient.get("GIT_CEILING_DIRECTORIES")
        env["GIT_CEILING_DIRECTORIES"] = os.pathsep.join([str(ceiling), *([kept] if kept else [])])
    return env


def push_barred_env() -> dict[str, str]:
    """One config entry that rewrites every push URL (the empty prefix matches all) to ``PUSH_REFUSED``: a push by the process this
    environment is given to fails whatever its credentials; fetch is untouched. It REPLACES the config count, so it is the whole of a
    child's ``GIT_CONFIG_*`` (an agent's own entries are never passed on)."""
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{PUSH_REFUSED}.pushInsteadOf", "GIT_CONFIG_VALUE_0": ""}
