"""Test doubles for checks: a throwaway git repo and a fake `bd` that answers what a test says.

Stdlib only; used by this package's tests and by anyone writing a new concern's fixtures.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
from pathlib import Path

from blueprint.tools.mise import NO_AUTO_INSTALL


def run_cli(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """`blueprint <argv>` in this process, as a CompletedProcess: no interpreter start and no package import per call.

    `cwd` is the process directory for the call (a guard judges the repo it runs in), restored after.
    """
    from blueprint.__main__ import main  # noqa: PLC0415 -- the engine imports the whole package; tests that never call this skip it

    out, err = io.StringIO(), io.StringIO()
    before = Path.cwd()
    code = 0
    try:
        if cwd is not None:
            os.chdir(cwd)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as stop:  # argparse exits 2 on a bad flag
                code = stop.code if isinstance(stop.code, int) else 1
    finally:
        os.chdir(before)
    return subprocess.CompletedProcess(["blueprint", *argv], code, out.getvalue(), err.getvalue())


class Repo:
    """A git repo, written to by a test and run through the engine with `env` (fake tools first on PATH)."""

    @classmethod
    def create(cls, root: Path, bin_dir: Path) -> Repo:
        """`git init` at `root`, with a committer identity."""
        root.mkdir()
        bin_dir.mkdir()
        (bin_dir.parent / "sysroot").mkdir()
        (bin_dir.parent / "tmp").mkdir()
        repo = cls(root, bin_dir)
        repo.git("init", "-q", "-b", "main")
        # What two `git config` calls write, without two process starts.
        with (root / ".git" / "config").open("a", encoding="utf-8") as config:
            config.write("[user]\n\temail = t@example.invalid\n\tname = t\n")
        repo.fake_bd({})  # the developer's own `bd` starts a database server (5 s a call): a test is not a backlog
        repo.fake_mise()  # the developer's own `mise lock` fetches over the network (~15 s): a test is not an install
        return repo

    def __init__(self, root: Path, bin_dir: Path) -> None:
        self.root = root
        self.bin_dir = bin_dir
        # Checks that look at well-known install locations (/usr/local/share/dotnet) read them under this root,
        # so a test never judges the developer's own machine.
        self.sysroot = bin_dir.parent / "sysroot"
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "BLUEPRINT_SYSTEM_ROOT": str(self.sysroot),
            # `stack.pytest-temp-base` walks `pytest-of-<user>` under the temp dir: the developer's own holds tens of thousands of
            # files (~2 s a walk, and ~20 s under load: shelf-d4qu), so a test reads an empty one of its own.
            "TMPDIR": str(bin_dir.parent / "tmp"),
            # A test installs nothing with the developer's mise and writes no shim of theirs (tools/mise.py).
            **NO_AUTO_INSTALL,
            "MISE_OFFLINE": "1",
            "MISE_SHIMS_DIR": str(bin_dir.parent / "shims"),
        }
        self.env.pop("DOTNET_ROOT", None)  # the developer's own install is not a fixture
        self.env.pop("BLUEPRINT_TIMEOUT", None)  # the developer's own raised timeout would change what a test's tool call may take
        for name in [n for n in self.env if n.startswith("PRE_COMMIT_")]:  # prek sets these while it runs a hook: a test is not a push
            del self.env[name]

    def fake_tool(self, path: Path, output: str) -> None:
        """An executable at `path` that prints `output` and exits 0, whatever it is asked."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{output}\nEOF\n", encoding="utf-8")
        path.chmod(0o755)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def declare_module(self, folder: str, stack: str = "node") -> None:
        """Append a `[[module]]` for `folder` to .config/blueprint.toml: render reads declared modules only (shelf-zc4m.6)."""
        path = self.root / ".config" / "blueprint.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        before = path.read_text(encoding="utf-8") if path.is_file() else ""
        path.write_text(f'{before}\n[[module]]\npath = "{folder.rstrip("/") or "."}"\nstack = "{stack}"\n', encoding="utf-8")

    def write_executable(self, rel: str, text: str) -> Path:
        path = self.write(rel, text)
        path.chmod(0o755)
        return path

    def git(self, *args: str) -> str:
        # Signing off: a developer's global `commit.gpgsign` must not hang or fail a throwaway repo's commits.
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
        """An empty bare git repository, written as files (no `git init` process: every test repo makes one)."""
        bare = self.bin_dir.parent / "dolt-remote.git"
        if not bare.is_dir():
            for folder in ("objects", "refs/heads", "refs/tags"):
                (bare / folder).mkdir(parents=True)
            (bare / "HEAD").write_text("ref: refs/heads/main\n")
            (bare / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = true\n")
        return bare

    def fake_mise(self) -> None:
        """A `mise` that does nothing and says nothing, so `mise lock` costs no network."""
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
        """A `bd` on PATH: `config show --json` reports `config`; `lint` exits `lint_exit`; `dolt remote list --json` names `remotes`.

        Each remote's url is `remote_url`, by default an empty bare git repo beside the test repo, so the reachability probe
        (`git ls-remote`) answers without a network."""
        shown = json.dumps([{"key": k, "value": v, "source": "config.yaml"} for k, v in config.items()])
        (self.bin_dir / "bd.json").write_text(shown)
        (self.bin_dir / "bd.lint").write_text(lint_out + "\n")
        url = remote_url or f"git+file://{self._bare_remote()}"
        (self.bin_dir / "bd.remotes").write_text(json.dumps([{"name": r, "url": url} for r in remotes]))
        (self.bin_dir / "bd").write_text(
            "#!/bin/sh\n"
            f'if [ "$1" = config ]; then cat "{self.bin_dir}/bd.json"; exit 0; fi\n'
            f'if [ "$1" = lint ]; then cat "{self.bin_dir}/bd.lint"; exit {lint_exit}; fi\n'
            f'if [ "$1" = dolt ]; then cat "{self.bin_dir}/bd.remotes"; exit 0; fi\n'
            "exit 0\n"
        )
        (self.bin_dir / "bd").chmod(0o755)
