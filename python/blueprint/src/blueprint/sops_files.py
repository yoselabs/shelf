from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.model_types import Context

SOPS_NAME = re.compile(r"(^|/)[^/]*\.sops(\.[^/]*)?$")
RULES_FILE = ".sops.yaml"


def sops_files(ctx: Context) -> list[str] | None:
    listed = ctx.listing()
    if listed is None:
        return None
    return [p for p in listed.tracked if p != RULES_FILE and SOPS_NAME.search(p)]
