from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from any_sandbox.box import Box

TEMP_DIRS = ("/private/tmp", "/private/var/folders")
ENV_EXAMPLES = "example|sample|template|dist"


def _q(x: object) -> str:
    return json.dumps(os.path.realpath(str(x)))


def profile(box: Box) -> str:
    hidden = " ".join(f"(subpath {_q(x)})" for x in box.hidden)
    allowed = [*box.writable, *box.reopened, *(TEMP_DIRS if box.temp else ())]
    keep = " ".join(f"(require-not (subpath {_q(x)}))" for x in allowed)
    back = "".join(f"(allow file-read* file-write* (subpath {_q(x)}))" for x in box.reopened)
    network = "" if box.network == "on" else "(deny network-outbound (remote ip))"
    out = (
        f"(version 1)(allow default){network}"
        f'(deny file-read* file-write* {hidden} (regex #"/\\.env$") (regex #"/\\.env\\.[^/]*$")){back}'
        f'(allow file-read* (regex #"/\\.env\\.({ENV_EXAMPLES})$"))'
        f'(deny file-write* (require-all {keep} (require-not (regex #"^/dev/"))))'
    )
    for x in box.frozen:
        free = " ".join(f"(require-not (subpath {_q(w)}))" for w in box.writable)
        out += f"(deny file-write* (require-all (subpath {_q(x)}) {free}))"
    return out
