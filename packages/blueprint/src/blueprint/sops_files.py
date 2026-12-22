"""Where a repo keeps its sops files: read by the secrets rows and by fact detection (the kernel never imports a row)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.model import Context

# A sops file by name: `x.sops`, `x.sops.yaml`, `x.secrets.env.sops`; `.sops.yaml` is the rules file, not a secret.
SOPS_NAME = re.compile(r"(^|/)[^/]*\.sops(\.[^/]*)?$")
RULES_FILE = ".sops.yaml"


def sops_files(ctx: Context) -> list[str] | None:
    """The tracked sops files; None outside a repository."""
    listed = ctx.listing()
    if listed is None:
        return None
    return [p for p in listed.tracked if p != RULES_FILE and SOPS_NAME.search(p)]
