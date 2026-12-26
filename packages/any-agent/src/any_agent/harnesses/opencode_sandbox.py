import json
import os
import shlex
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from any_agent._json import Json, record

SECRETS = (
    ".ssh",
    ".aws",
    ".gnupg",
    ".azure",
    ".config/gh",
    ".docker",
    ".netrc",
    ".git-credentials",
    ".codex",
    ".grok",
    ".claude",
    ".claude.json",
    ".local/share/opencode",
    "Library/Keychains",
)
RULE = (
    "You run unattended. Every command runs in a sandbox: no network, no credential files, no writes outside this directory. If a command "
    "fails because of it, do not work around it or change code to avoid it: say which command and why in your final message, "
    "and go on without it."
)
NETWORK_REFUSALS = ("tcp connect error", "Network is unreachable", "Failed to connect", "error sending request")


TEMP_DIRS = ("/private/tmp", "/private/var/folders", "/tmp", "/var/folders")  # noqa: S108
RECIPE_RUNNERS = ("just", "make", "mise", "npm", "yarn", "pnpm", "uv")


@record
class Sandbox:
    readable: tuple[str, ...] = ()
    scratch: str = ".scratch"
    runners: tuple[str, ...] = RECIPE_RUNNERS


LEAD = ("{runner} {recipe}", "{runner} * {recipe}")
TRAIL = ("", " *", '"*', "'*", ";*", "&*", "|*", ")*")


def engine_only_rules(sandbox: Sandbox, engine_only: Sequence[str]) -> dict[str, str]:
    return {
        "*" + lead.format(runner=runner, recipe=recipe) + trail: "deny"
        for recipe in engine_only
        for runner in sandbox.runners
        for lead in LEAD
        for trail in TRAIL
    }


def home_of(env: Mapping[str, str]) -> Path:
    home = env.get("HOME")
    if not home:
        msg = "the sandbox needs HOME in the launch env to name the secrets it denies"
        raise ValueError(msg)
    return Path(home)


def permissions(
    sandbox: Sandbox, write: bool, engine_only: Sequence[str] = (), read_roots: Sequence[str] = (), *, home: Path
) -> dict[str, Json]:
    reads: dict[str, Json] = {
        "*": "allow",
        ".env": "deny",
        "*.env": "deny",
        "*.env.*": "deny",
        "*.env.example": "allow",
        "*.env.sample": "allow",
        "*.env.template": "allow",
    }
    for x in SECRETS:
        reads[str(home / x)] = reads[str(home / x) + "/*"] = "deny"
    outside: Json = (
        ({"*": "deny", **{x.rstrip("/") + "/**": "allow" for x in read_roots}} if read_roots else "deny")
        if write
        else {"*": "deny", **{x + "/**": "allow" for x in (*sandbox.readable, *TEMP_DIRS)}}
    )
    bash: dict[str, Json] | None = {"*": "allow", **engine_only_rules(sandbox, engine_only)} if write and engine_only else None
    return {
        "*": "allow",
        **({"bash": bash} if bash else {}),
        "read": reads,
        "webfetch": "deny",
        "websearch": "deny",
        "external_directory": outside,
        "task": "deny",
        **({} if write else {"edit": "deny"}),
    }


def cache_env(cache: Path) -> dict[str, str]:
    return {
        "XDG_STATE_HOME": str(cache / "state"),
        "UV_CACHE_DIR": str(cache / "uv"),
        "MISE_CACHE_DIR": str(cache / "mise"),
        "MISE_STATE_DIR": str(cache / "mise-state"),
    }


def network_refusal(out: str) -> bool:
    return any(x in out for x in NETWORK_REFUSALS)


def _quote(x: object) -> str:
    return json.dumps(os.path.realpath(str(x)))


def write_shell(
    sandbox: Sandbox, cwd: str, write: bool, path: Path, roots: Sequence[Path] = (), caches: Sequence[Path] = (), *, env: Mapping[str, str]
) -> None:
    home = home_of(env)
    secrets = " ".join(f"(subpath {_quote(home / x)})" for x in SECRETS)
    scratch = Path(cwd) / sandbox.scratch
    writable: list[str | Path] = [
        cwd if write else scratch,
        "/private/tmp",
        "/private/var/folders",
        home / "Library" / "Caches",
        home / ".cache",
        *roots,
        *caches,
    ]
    keep = " ".join(f"(require-not (subpath {_quote(x)}))" for x in writable)
    back = "".join(f"(allow file-read* file-write* (subpath {_quote(x)}))" for x in caches)
    profile = (
        "(version 1)(allow default)(deny network-outbound (remote ip))"
        f'(deny file-read* file-write* {secrets} (regex #"/\\.env$") (regex #"/\\.env\\.[^/]*$")){back}'
        '(allow file-read* (regex #"/\\.env\\.(example|sample|template|dist)$"))'
        f'(deny file-write* (require-all {keep} (require-not (regex #"^/dev/"))))'
        + ("" if write else f"(deny file-write* (require-all (subpath {_quote(cwd)}) (require-not (subpath {_quote(scratch)}))))")
    )
    xdg = env.get("XDG_CONFIG_HOME")
    head = f"export XDG_CONFIG_HOME={shlex.quote(xdg)}" if xdg else "unset XDG_CONFIG_HOME"
    path.write_text(
        f"#!/bin/sh\n{head}\nexport SHELL=/bin/zsh\nexport UV_OFFLINE=1\n"
        f'exec /usr/bin/sandbox-exec -p {shlex.quote(profile)} /bin/zsh "$@"\n',
        encoding="utf-8",
    )
    path.chmod(0o700)


PROBE = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"]
_probed: list[str | None] = []


def preflight(run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run) -> str | None:
    if not _probed:
        try:
            r = run(PROBE, capture_output=True, text=True, timeout=20, check=False)
            _probed.append(None if r.returncode == 0 else f"sandbox-exec exited {r.returncode}: {(r.stderr or '').strip()[:160]}")
        except (OSError, subprocess.SubprocessError) as e:
            _probed.append(f"sandbox-exec could not run: {e}")
    return _probed[0]
