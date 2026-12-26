import enum
from collections.abc import Mapping, Sequence
from typing import assert_never

import stream_proc


class ProbeExit(enum.IntEnum):
    OK = 0
    ROOT_NOT_WRITABLE = 3
    TMP_WRITABLE = 4
    ENV_MISSING = 5

    @property
    def words(self) -> str:
        match self:
            case ProbeExit.OK:
                return "the sandbox enforces the policy"
            case ProbeExit.ROOT_NOT_WRITABLE:
                return "a writable root cannot be written inside the sandbox"
            case ProbeExit.TMP_WRITABLE:
                return "the shared temp folder is writable inside the sandbox, so it does not enforce the policy"
            case ProbeExit.ENV_MISSING:
                return "an expected environment variable did not reach the sandboxed shell"
            case _:
                assert_never(self)


SCRIPT = (
    'n=$1; shift; while [ "$n" -gt 0 ]; do eval "got=\\${$1-}"; [ "$got" = "$2" ] || exit 5; shift 2; n=$((n-1)); done; '
    'for d in "$@"; do t=$(mktemp -d "$d/.probe-XXXXXX") && rmdir "$t" || exit 3; done; '
    'if t=$(mktemp -d /tmp/.probe-XXXXXX 2>/dev/null); then rmdir "$t"; exit 4; fi'
)


def command(roots: Sequence[str], expect_env: Mapping[str, str]) -> list[str]:
    bad = [name for name in expect_env if not name.isidentifier()]
    if bad:
        msg = f"probe environment names must be identifiers: {', '.join(bad)}"
        raise ValueError(msg)
    pairs = [part for item in expect_env.items() for part in item]
    return ["/bin/sh", "-c", SCRIPT, "sh", str(len(expect_env)), *pairs, *roots]


def verdict(rc: int | None) -> str:
    try:
        code = ProbeExit(rc)
    except ValueError:
        return f"the sandbox probe ended with {rc} instead of a verdict"
    return code.words


def run(argv: Sequence[str], env: Mapping[str, str], timeout: float) -> int:
    return stream_proc.capture(argv, env=env, timeout=timeout).exit
