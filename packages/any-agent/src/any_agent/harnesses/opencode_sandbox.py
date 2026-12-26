import shlex
from collections.abc import Mapping, Sequence
from pathlib import Path

from any_sandbox import CREDENTIALS, Box, check, profile

from any_agent._json import Json, record

SECRETS = CREDENTIALS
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


def write_shell(
    sandbox: Sandbox, cwd: str, write: bool, path: Path, roots: Sequence[Path] = (), caches: Sequence[Path] = (), *, env: Mapping[str, str]
) -> None:
    home = home_of(env)
    box = Box(
        writable=(Path(cwd) if write else Path(cwd) / sandbox.scratch, home / "Library" / "Caches", home / ".cache", *roots),
        hidden=tuple(home / x for x in SECRETS),
        frozen=() if write else (Path(cwd),),
        reopened=tuple(caches),
    )
    text = profile(box)
    xdg = env.get("XDG_CONFIG_HOME")
    head = f"export XDG_CONFIG_HOME={shlex.quote(xdg)}" if xdg else "unset XDG_CONFIG_HOME"
    path.write_text(
        f'#!/bin/sh\n{head}\nexport SHELL=/bin/zsh\nexport UV_OFFLINE=1\nexec /usr/bin/sandbox-exec -p {shlex.quote(text)} /bin/zsh "$@"\n',
        encoding="utf-8",
    )
    path.chmod(0o700)


def preflight() -> str | None:
    return check()
