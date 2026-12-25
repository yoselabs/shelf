"""mise: its config file."""

from __future__ import annotations

CONFIG = "mise.toml"
LOCK = "mise.lock"
# A shim over a pin that is not installed downloads it, then rewrites every shim to the first `mise` on PATH. Asking a tool its
# version must do neither.
NO_AUTO_INSTALL = dict.fromkeys(("MISE_AUTO_INSTALL", "MISE_EXEC_AUTO_INSTALL", "MISE_NOT_FOUND_AUTO_INSTALL"), "false")
