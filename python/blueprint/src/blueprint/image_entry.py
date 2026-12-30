from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date

    from blueprint.config_table import Table


@dataclass(frozen=True)
class ImageEntry:
    image: str = ""
    dockerfile: str = ""
    context: str = ""
    compose: str = ""
    said: str = ""
    confirmed_on: date | None = None
    decided_by: str = ""
    approved_claim: str = ""
    homelab_stack: str = ""
    homelab_said: str = ""


def read(t: Table) -> ImageEntry:
    return ImageEntry(
        t.text("image"),
        t.text("dockerfile"),
        t.text("context"),
        t.text("compose"),
        t.text("said"),
        t.day("confirmed_on"),
        t.text("decided_by"),
        t.text("approved_claim"),
        t.text("homelab-stack"),
        t.text("homelab-said"),
    )
