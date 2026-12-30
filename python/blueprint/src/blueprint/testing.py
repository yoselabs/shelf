from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import docker_scaffold, exception_cli, image_registry, image_updates
from blueprint.cli_args import build_parser
from blueprint.tools import testing_installers
from blueprint.tools.mise import NO_AUTO_INSTALL

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import date


def _captured_cli(arguments: list[str], invoke: Callable[[], int]) -> subprocess.CompletedProcess[str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            code = invoke()
        except SystemExit as error:
            code = error.code if isinstance(error.code, int) else 1
    return subprocess.CompletedProcess(arguments, code, stdout.getvalue(), stderr.getvalue())


def run_exception_cli(repo: Path, words: Sequence[str], today: date) -> subprocess.CompletedProcess[str]:
    arguments = ["exception", *words, "--repo", str(repo)]
    return _captured_cli(arguments, lambda: exception_cli.execute(build_parser("").parse_args(arguments), today))


def run_container_cli(words: list[str], resolver: Callable[[str], str]) -> subprocess.CompletedProcess[str]:
    return _captured_cli(words, lambda: docker_scaffold.command(build_parser("").parse_args(words), resolver))


def run_image_update_cli(
    words: list[str],
    resolver: Callable[[str], str] = image_registry.resolve,
    paths: Callable[[Path], list[str]] = image_updates.tracked,
) -> int:
    return image_updates.command(build_parser("").parse_args(words), resolver, paths)


def run_cli(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    from blueprint.__main__ import main  # noqa: PLC0415

    before = Path.cwd()
    try:
        if cwd is not None:
            os.chdir(cwd)
        return _captured_cli(["blueprint", *argv], lambda: main(argv))
    finally:
        os.chdir(before)


_GIT_CONFIG = """[core]
\trepositoryformatversion = 0
\tfilemode = true
\tbare = false
\tlogallrefupdates = true
[user]
\temail = t@example.invalid
\tname = t
[gc]
\tauto = 0
[maintenance]
\tauto = false
"""
_FOLDED_PATHS = """[core]
\tignorecase = true
\tprecomposeunicode = true
"""


def _empty_git_repo(root: Path) -> None:
    git_dir = root / ".git"
    for folder in ("hooks", "info", "objects/info", "objects/pack", "refs/heads", "refs/tags"):
        (git_dir / folder).mkdir(parents=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    folds_case = (git_dir / "head").exists()
    (git_dir / "config").write_text(_GIT_CONFIG + (_FOLDED_PATHS if folds_case else ""), encoding="utf-8")


class Repo:
    @classmethod
    def create(cls, root: Path, bin_dir: Path) -> Repo:
        _empty_git_repo(root)
        bin_dir.mkdir()
        (bin_dir.parent / "sysroot").mkdir()
        (bin_dir.parent / "tmp").mkdir()
        repo = cls(root, bin_dir)
        repo.fake_bd({})
        repo.fake_mise()
        testing_installers.write(bin_dir, repo.env)
        return repo

    def __init__(self, root: Path, bin_dir: Path) -> None:
        self.root = root
        self.bin_dir = bin_dir
        self.sysroot = bin_dir.parent / "sysroot"
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "BLUEPRINT_SYSTEM_ROOT": str(self.sysroot),
            "TMPDIR": str(bin_dir.parent / "tmp"),
            **NO_AUTO_INSTALL,
            "MISE_OFFLINE": "1",
            "MISE_SHIMS_DIR": str(bin_dir.parent / "shims"),
        }
        self.env.pop("DOTNET_ROOT", None)
        self.env.pop("BLUEPRINT_TIMEOUT", None)
        for name in [n for n in self.env if n.startswith("PRE_COMMIT_")]:
            del self.env[name]

    def fake_tool(self, path: Path, output: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{output}\nEOF\n", encoding="utf-8")
        path.chmod(0o755)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def declare_module(self, folder: str, stack: str = "node") -> None:
        path = self.root / ".config" / "blueprint.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        before = path.read_text(encoding="utf-8") if path.is_file() else ""
        path.write_text(f'{before}\n[[module]]\npath = "{folder.rstrip("/") or "."}"\nstack = "{stack}"\n', encoding="utf-8")

    def write_executable(self, rel: str, text: str) -> Path:
        path = self.write(rel, text)
        path.chmod(0o755)
        return path

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", "test", "--no-verify")

    def _bare_remote(self) -> Path:
        bare = self.bin_dir.parent / "dolt-remote.git"
        if not bare.is_dir():
            for folder in ("objects", "refs/heads", "refs/tags"):
                (bare / folder).mkdir(parents=True)
            (bare / "HEAD").write_text("ref: refs/heads/main\n")
            (bare / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = true\n")
        return bare

    def fake_mise(self) -> None:
        self.fake_tool(self.bin_dir / "mise", "")

    def fake_bd(
        self,
        config: dict[str, str],
        *,
        lint_exit: int = 0,
        lint_out: str = "",
        remotes: tuple[str, ...] = ("origin",),
        remote_url: str | None = None,
    ) -> None:
        shown = json.dumps([{"key": k, "value": v, "source": "config.yaml"} for k, v in config.items()])
        (self.bin_dir / "bd.json").write_text(shown)
        (self.bin_dir / "bd.lint").write_text(lint_out + "\n")
        url = remote_url or f"git+file://{self._bare_remote()}"
        (self.bin_dir / "bd.remotes").write_text(json.dumps([{"name": r, "url": url} for r in remotes]))
        (self.bin_dir / "bd").write_text(
            "#!/bin/sh\n"
            'if [ "$1" = --readonly ]; then shift; fi\n'
            f'if [ "$1" = config ]; then cat "{self.bin_dir}/bd.json"; exit 0; fi\n'
            f'if [ "$1" = lint ]; then cat "{self.bin_dir}/bd.lint"; exit {lint_exit}; fi\n'
            f'if [ "$1" = dolt ]; then cat "{self.bin_dir}/bd.remotes"; exit 0; fi\n'
            "exit 0\n"
        )
        (self.bin_dir / "bd").chmod(0o755)
