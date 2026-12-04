"""static-kit -- the browser half of a no-build dashboard page: plain ES modules, no imports from outside, no build step.

The modules ship as files next to this module: ``kit_dir()`` is their folder and ``module_names()`` their file names. A consumer
serves or copies them byte for byte (``shelf-vendor`` vendors a package's files the same way) and imports them from its own
page code; ``static-page-check`` then lints the page, kit files included.

- ``http.js``: ``getJson`` and ``HttpError`` (status and the server's one-word reason)
- ``stream.js``: ``liveStream`` (server-sent events with resync on every open, ``close()``)
- ``elapsed.js``: ``createElapsedClock`` (a monotonic client clock for durations the server measured)
- ``hashroute.js``: ``initHashRoute`` (``location.hash`` and a page's route, in step)
- ``follow.js``: ``followCursor`` (one in-flight poll, a stale-selection guard)
- ``tail.js``: ``stickToEnd`` (follow a live log only when the reader is at its end)
- ``a11y.js``: card activation, tab lists, modal dialog focus
- ``fmt.js``: ``fmtDur``, ``fmtSpan``, ``humanCount``, the twin of ``timefmt``
- ``dom.js``: ``$`` and ``el``; ``words.js``: ``makeSay`` and ``wordNode``
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["kit_dir", "module_names"]


def kit_dir() -> Path:
    """The folder holding the kit's ``.js`` modules."""
    return Path(__file__).parent


def module_names() -> list[str]:
    """The file names of the kit's modules, sorted."""
    return sorted(p.name for p in kit_dir().glob("*.js"))
