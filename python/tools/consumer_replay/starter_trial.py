from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


ALLOWLIST = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "TMPDIR",
        "SSL_CERT_FILE",
        "NIX_SSL_CERT_FILE",
        "LC_ALL",
        "LC_CTYPE",
        "LC_NUMERIC",
        "LC_TIME",
        "LC_COLLATE",
        "LC_MONETARY",
        "LC_MESSAGES",
        "LC_PAPER",
        "LC_NAME",
        "LC_ADDRESS",
        "LC_TELEPHONE",
        "LC_MEASUREMENT",
        "LC_IDENTIFICATION",
        "UV_CACHE_DIR",
        "MISE_DATA_DIR",
        "MISE_CACHE_DIR",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "XDG_RUNTIME_DIR",
    }
)
PROXY_VARIABLES = frozenset({"http_proxy", "https_proxy", "ftp_proxy", "all_proxy", "no_proxy"})


def build_env(outer: Mapping[str, str], overlay: Mapping[str, str]) -> dict[str, str]:
    env = {name: value for name, value in outer.items() if name in ALLOWLIST}
    for name, value in outer.items():
        if name.lower() not in PROXY_VARIABLES or "@" in value:
            continue
        if name.lower() == "no_proxy":
            if not any(part in value for part in ("/", "?", "#")):
                env[name] = value
            continue
        try:
            proxy = urlsplit(value)
            safe = proxy.hostname and not (proxy.username or proxy.password or proxy.query or proxy.fragment)
            if safe and proxy.scheme in {"http", "https", "socks4", "socks5", "socks5h"} and proxy.path in {"", "/"}:
                env[name] = value
        except ValueError:
            continue
    return {**env, **overlay}


def _starter_command(argv: list[str], repo: Path, env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    sys.stdout.write(f"starter trial: {shlex.join(argv)}\n")
    sys.stdout.flush()
    done = subprocess.run(argv, cwd=repo, env=dict(env), capture_output=True, text=True, check=False, timeout=900)
    if done.returncode:
        sys.stderr.write(done.stdout)
        sys.stderr.write(done.stderr)
    return done


def run(repo: Path, engine: Sequence[str], env: Mapping[str, str]) -> None:
    initialize = ["uv", "init", "--package", "--name", "blueprint-starter", "--vcs", "none", "--no-workspace", "--author-from", "none"]
    _trial(repo, engine, env, initialize, ["uv", "run", "just", "check"])


def node(repo: Path, engine: Sequence[str], env: Mapping[str, str]) -> None:
    _trial(repo, engine, env, ["npm", "init", "-y"], ["just", "check"])


def _trial(repo: Path, engine: Sequence[str], env: Mapping[str, str], initialize: list[str], check: list[str]) -> None:
    repo.mkdir()
    trusted = {**env, "MISE_TRUSTED_CONFIG_PATHS": os.pathsep.join(filter(None, (env.get("MISE_TRUSTED_CONFIG_PATHS"), str(repo))))}
    commands = [
        ["git", "init"],
        initialize,
    ]
    for argv in commands:
        _starter_command(argv, repo, trusted).check_returncode()
    planned = _starter_command([*engine, "--json"], repo, trusted)
    if planned.returncode not in {0, 1, 2}:
        planned.check_returncode()
    digest = json.loads(planned.stdout)["digest"]
    _starter_command([*engine, "apply", "--approve", digest], repo, trusted).check_returncode()
    _starter_command(check, repo, trusted).check_returncode()
