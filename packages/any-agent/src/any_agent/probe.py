"""The sandbox probe: prove the host enforces a policy before a worker is launched under it.

`CodexAccess.probe_argv` runs a small shell script under `codex sandbox` with the same policy a launch would get. It exits 0 only when the
sandbox behaves as the policy says: the expected environment reached the shell, every writable root is writable, and `/tmp` is not.
`verdict(rc)` names any other exit. The script reads nothing but its arguments, so a value is never spliced into shell text.
"""

import enum
from collections.abc import Mapping, Sequence
from typing import assert_never

import stream_proc


class ProbeExit(enum.IntEnum):
    """The probe script's exit codes."""

    OK = 0
    ROOT_NOT_WRITABLE = 3  # a writable root could not hold a new folder
    TMP_WRITABLE = 4  # the shared temp folder took a new folder: the sandbox does not hold
    ENV_MISSING = 5  # an expected environment variable was absent or different

    @property
    def words(self) -> str:
        """The exit in words."""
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


# `$1` = how many NAME VALUE pairs follow, then the pairs, then the roots. Creates and removes a folder of an unpredictable name in each
# root (no `rm`), then fails when it can create one in /tmp.
SCRIPT = (
    'n=$1; shift; while [ "$n" -gt 0 ]; do eval "got=\\${$1-}"; [ "$got" = "$2" ] || exit 5; shift 2; n=$((n-1)); done; '
    'for d in "$@"; do t=$(mktemp -d "$d/.probe-XXXXXX") && rmdir "$t" || exit 3; done; '
    'if t=$(mktemp -d /tmp/.probe-XXXXXX 2>/dev/null); then rmdir "$t"; exit 4; fi'
)


def command(roots: Sequence[str], expect_env: Mapping[str, str]) -> list[str]:
    """The `sh -c` argv of the probe: `expect_env` names must reach the shell with these values, `roots` must be writable."""
    bad = [name for name in expect_env if not name.isidentifier()]
    if bad:
        msg = f"probe environment names must be identifiers: {', '.join(bad)}"
        raise ValueError(msg)
    pairs = [part for item in expect_env.items() for part in item]
    return ["/bin/sh", "-c", SCRIPT, "sh", str(len(expect_env)), *pairs, *roots]


def verdict(rc: int | None) -> str:
    """The probe's exit in words; a code the script does not use is named as such."""
    try:
        code = ProbeExit(rc)
    except ValueError:
        return f"the sandbox probe ended with {rc} instead of a verdict"
    return code.words


def run(argv: Sequence[str], env: Mapping[str, str], timeout: float) -> int:
    """Run a probe argv (`CodexAccess.probe_argv`) with `env` -> its exit code (124 on a timeout); `verdict` reads it."""
    return stream_proc.capture(argv, env=env, timeout=timeout).exit
