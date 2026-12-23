"""Lock, sync, render and verification inside the upgrade's publication boundary.

Forecast metadata is not wired yet: unexpected non-shelf lock changes are not checked
in this slice. File rollback cannot undo changes to the synced virtual environment.

Child environment allowlist: PATH, HOME, USER, LANG, LC_*, TMPDIR, SSL_CERT_FILE,
SSL_CERT_DIR, SSH_AUTH_SOCK; HTTP_PROXY, HTTPS_PROXY, NO_PROXY, ALL_PROXY in any case;
UV_CACHE_DIR, UV_INDEX*, UV_DEFAULT_INDEX, UV_EXTRA_INDEX_URL, UV_KEYRING_PROVIDER,
UV_HTTP_TIMEOUT, UV_NATIVE_TLS and UV_PYTHON_INSTALL_DIR.
Also allowed: XDG_CONFIG_HOME, XDG_CACHE_HOME, XDG_DATA_HOME, XDG_STATE_HOME,
XDG_RUNTIME_DIR, UV_OFFLINE, UV_PYTHON_DOWNLOADS, UV_INSECURE_HOST, NETRC,
GIT_SSH_COMMAND, GIT_SSH, GIT_ASKPASS and GIT_TERMINAL_PROMPT. GIT_CONFIG_COUNT/KEY_*/VALUE_*
are excluded because they can set core.worktree, core.hooksPath or includes, as are
GIT_DIR/WORK_TREE/INDEX_FILE/COMMON_DIR/NAMESPACE. UV_PROJECT_ENVIRONMENT is ignored:
uv sync uses the project's default environment. All other variables are dropped.
Symlinked AGENTS.md is refused before publication, never followed for capture.
Known timeout gap: subprocess.run kills uv only; uv's child build processes are not killed.
"""

from __future__ import annotations

import errno
import os
import stat
import subprocess
import time
import tomllib
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypeVar
from urllib.parse import parse_qs, urlsplit

from blueprint import agents_block, agents_docs, config, module_parts, node_gate, parts_folder, render, runner, shelf_sources, values
from blueprint.errors import BlueprintError
from blueprint.migration_snapshot import PrepareError, read_snapshot
from blueprint.model import toml_table, without_git_location
from blueprint.names import canonical_name
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_EngineValue = TypeVar("_EngineValue")


class Process(Protocol):
    """A checked, bounded process invocation; failures raise with their cause."""

    def __call__(self, argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None: ...


def run_process(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
    """Run uv with a timeout and retain a bounded diagnostic tail on failure."""
    try:
        subprocess.run(argv, cwd=cwd, env=process_environment(env), check=True, capture_output=True, text=True, timeout=300)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        reason = f"timed out after {error.timeout}s" if isinstance(error, subprocess.TimeoutExpired) else f"exit {error.returncode}"
        message = _steps_process_diagnostic(argv, cwd, reason, error.stderr)
        raise BlueprintError(message) from error


def process_environment(env: Mapping[str, str]) -> dict[str, str]:
    """The explicit environment permitted to affect uv's child process."""
    names = {
        "PATH",
        "HOME",
        "USER",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
        "UV_OFFLINE",
        "UV_NO_GITHUB_FAST_PATH",  # without it uv takes a tag's commit from GitHub's API, past any git `insteadOf`
        "MISE_TRUSTED_CONFIG_PATHS",  # the operator's per-run trust; untrusted, every mise shim in the child refuses
        "UV_PYTHON_DOWNLOADS",
        "UV_INSECURE_HOST",
        "NETRC",
        "GIT_SSH_COMMAND",
        "GIT_SSH",
        "GIT_ASKPASS",
        "GIT_TERMINAL_PROMPT",
        "LANG",
        "TMPDIR",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "SSH_AUTH_SOCK",
        "UV_CACHE_DIR",
        "UV_DEFAULT_INDEX",
        "UV_EXTRA_INDEX_URL",
        "UV_KEYRING_PROVIDER",
        "UV_HTTP_TIMEOUT",
        "UV_NATIVE_TLS",
        "UV_PYTHON_INSTALL_DIR",
    }
    proxy = {"http_proxy", "https_proxy", "no_proxy", "all_proxy"}
    return {name: value for name, value in env.items() if name in names or name.startswith(("LC_", "UV_INDEX")) or name.lower() in proxy}


def _steps_process_diagnostic(argv: tuple[str, ...], cwd: Path, reason: str, stderr: str | bytes | None) -> str:
    text = stderr.decode("utf-8", errors="backslashreplace") if isinstance(stderr, bytes) else stderr or ""
    tail = "\n".join(text.splitlines()[-20:])[-4096:]
    return f"{' '.join(argv)} in {cwd}: {reason}\n{tail}"


@dataclass
class Steps:
    """Own originals and step timings for one publication, restoring in reverse write order."""

    repo: Path
    owners: tuple[str, ...]
    originals: dict[str, bytes | None] = field(default_factory=dict)
    original_modes: dict[str, int] = field(default_factory=dict)
    missing_directories: set[str] = field(default_factory=set)
    write_order: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    restored: list[str] = field(default_factory=list)
    forecast: str = "forecast unavailable"

    def capture(self, names: tuple[str, ...]) -> None:
        for name in names:
            if name in self.originals:
                continue
            relative = Path(name)
            if not name or relative.is_absolute() or ".." in relative.parts:
                message = f"unsafe upgrade destination: {name!r}"
                raise PrepareError(message)
            path = self.repo / name
            # read_snapshot rejects linked parents, hardlinks and non-regular files.
            parent = path.parent
            while parent != self.repo:
                if parent.is_symlink():
                    message = f"linked upgrade destination: {name}"
                    raise PrepareError(message)
                if not parent.exists():
                    self.missing_directories.add(parent.relative_to(self.repo).as_posix())
                parent = parent.parent
            if path.exists() or path.is_symlink():
                self.originals[name] = read_snapshot(self.repo, name).data
                self.original_modes[name] = stat.S_IMODE(path.stat(follow_symlinks=False).st_mode)
            else:
                self.originals[name] = None

    def measure(self, name: str, action: Callable[[], object]) -> None:
        started = time.monotonic()
        try:
            action()
        finally:
            self.timings[name] = time.monotonic() - started

    def mark(self, names: tuple[str, ...]) -> None:
        self.write_order.extend(names)

    def restore(self) -> list[Exception]:
        errors: list[Exception] = []
        restored: set[str] = set()
        for name in reversed(self.write_order):
            if name in restored:
                continue
            restored.add(name)
            try:
                self.restored.append(self.restore_file(name))
            except (OSError, PrepareError, KeyboardInterrupt) as error:
                errors.append(OSError(f"unknown state: {name}; restore failed: {type(error).__name__}: {error}"))
        return [*errors, *self.restore_directories()]

    def restore_directories(self) -> list[Exception]:
        errors: list[Exception] = []
        for name in sorted(self.missing_directories, key=lambda value: (len(Path(value).parts), value), reverse=True):
            try:
                (self.repo / name).rmdir()
            except OSError as error:
                if error.errno in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
                    self.restored.append(f"directory already absent or retained nonempty: {name}: {error}")
                else:
                    errors.append(OSError(f"unknown state: {name}; directory cleanup failed: {error}"))
        return errors

    def restore_file(self, name: str) -> str:
        original = self.originals[name]
        if original is not None and self.unchanged(name, original):
            return f"unchanged: {name}"
        with ExitStack() as stack:
            try:
                parent = os.open(self.repo, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                stack.callback(os.close, parent)
                for part in Path(name).parts[:-1]:
                    parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                    stack.callback(os.close, parent)
                if original is None:
                    os.unlink(Path(name).name, dir_fd=parent)
                else:
                    self.restore_bytes(parent, Path(name).name, original, mode=self.original_modes[name])
            except FileNotFoundError as error:
                if original is not None:
                    raise
                return f"already absent: {name}: {error}"
        return f"restored: {name}"

    def unchanged(self, name: str, original: bytes) -> bool:
        path = self.repo / name
        return (
            path.is_file()
            and read_snapshot(self.repo, name).data == original
            and stat.S_IMODE(path.stat(follow_symlinks=False).st_mode) == self.original_modes[name]
        )

    def restore_bytes(self, parent: int, name: str, original: bytes, *, mode: int) -> None:
        descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, mode, dir_fd=parent)
        with os.fdopen(descriptor, "wb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                message = f"restore requires a single-link regular destination: {name}"
                raise PrepareError(message)
            stream.write(original)
            stream.truncate()
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())

    def execute(self, process: Process, env: Mapping[str, str]) -> None:
        environment = process_environment(env)
        locks = tuple((Path(owner) / uv_tool.LOCK).as_posix() for owner in self.owners)
        self.mark(locks)
        self.measure("lock", lambda: self.invoke(process, ("uv", "lock"), environment))
        self.measure("forecast", self.check_forecast)
        self.measure("sync", lambda: self.invoke(process, ("uv", "sync", "--locked"), environment))
        targets = render_targets(self.repo)
        self.capture(targets)
        if render_targets(self.repo) != targets:
            message = "render destinations changed during capture: retry the upgrade"
            raise PrepareError(message)
        self.mark(targets)
        self.measure("render", lambda: _steps_engine_call("render", lambda: render.write(self.repo)))

    def check_forecast(self) -> None:
        """Record uncertainty until impact expectations enter the migration plan."""
        self.forecast = "forecast unavailable"

    def invoke(self, process: Process, argv: tuple[str, ...], env: Mapping[str, str]) -> None:
        for owner in self.owners:
            process(argv, cwd=self.repo / owner, env=env)

    def changed(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                name
                for name, original in self.originals.items()
                if (read_snapshot(self.repo, name).data if (self.repo / name).exists() else None) != original
            )
        )


def lock_owners(repo: Path, filenames: tuple[str, ...]) -> tuple[str, ...]:
    """Declaring uv workspace or standalone project; ancestor locks serve manifestless folders."""
    folders = (Path(name).parent for name in filenames if Path(name).name == "pyproject.toml")
    return tuple(sorted({_steps_lock_owner(repo, folder).as_posix() for folder in folders}))


def _steps_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _steps_workspace_definition(root: Path) -> dict[str, object] | None:
    data = _steps_manifest(root / "pyproject.toml")
    uv = toml_table(toml_table(data, "tool"), "uv")
    return toml_table(uv, "workspace") if "workspace" in uv else None


def _steps_workspace_contains(root: Path, project: Path, workspace: dict[str, object]) -> bool:
    if project == root:
        return True
    members, excluded = workspace.get("members", []), workspace.get("exclude", [])
    if not isinstance(members, list) or not isinstance(excluded, list):
        message = f"invalid uv workspace globs: {root}"
        raise PrepareError(message)
    return _steps_workspace_match(root, project, members) and not _steps_workspace_match(root, project, excluded)


def _steps_workspace_match(root: Path, project: Path, patterns: list[object]) -> bool:
    for pattern in patterns:
        if not isinstance(pattern, str):
            message = "uv workspace glob must be a string"
            raise TypeError(message)
        if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            message = f"unsafe uv workspace glob: {pattern!r}"
            raise PrepareError(message)
        if project in sorted(root.glob(pattern)):
            return True
    return False


def _steps_lock_owner(repo: Path, folder: Path) -> Path:
    if folder.is_absolute() or ".." in folder.parts:
        message = f"unsafe lock project: {folder}"
        raise PrepareError(message)
    project = repo / folder
    standalone = "project" in _steps_manifest(project / "pyproject.toml")
    fallback: Path | None = None
    for relative in (folder, *folder.parents):
        candidate = repo / relative
        workspace = _steps_workspace_definition(candidate)
        if workspace is not None:
            return candidate.relative_to(repo) if _steps_workspace_contains(candidate, project, workspace) else folder
        if fallback is None and (candidate / uv_tool.LOCK).is_file():
            fallback = candidate.relative_to(repo)
        if candidate != project and "project" in _steps_manifest(candidate / "pyproject.toml"):
            return folder if standalone or fallback is None else fallback
    return fallback if fallback is not None and not standalone else folder


def render_targets(repo: Path) -> tuple[str, ...]:
    """Preflight render and enumerate creates, replacements and removals in write order."""
    if not isinstance(repo, Path):
        message = "render repository must be a Path"
        raise TypeError(message)
    return _steps_engine_call("render preflight", lambda: _steps_render_destinations(repo))


def _steps_render_destinations(repo: Path) -> tuple[str, ...]:
    if (repo / agents_block.FILE).is_symlink():
        message = "symlinked AGENTS.md: upgrade refuses linked render destinations before writing"
        raise PrepareError(message)
    rendered = render.preflight(repo)
    present = sorted(
        path.relative_to(repo).as_posix()
        for folder in (render.FOLDER, parts_folder.LEGACY)
        for pattern in ("*.just", "modules/*.just", parts_folder.STEP_INPUTS)
        for path in (repo / folder).glob(pattern)
    )
    modules = [node_gate.module_justfile(folder) for folder in module_parts.own_folders(repo)]
    justfile = next((name for name in render.JUSTFILES if (repo / name).is_file()), "justfile")
    docs: list[str] = []
    if agents_block.on(repo):
        texts, _missing = agents_docs.preflight(repo)
        docs = [*texts, *sorted(path.relative_to(repo).as_posix() for path in (repo / "docs/agents").glob("*.md"))]
    return (*rendered, *sorted(set(present) - set(rendered)), *modules, justfile, agents_block.FILE, *docs, agents_block.FILE)


def verify_upgrade(repo: Path, env: Mapping[str, str]) -> runner.Run:
    """Use the check engine in process; red findings remain report data."""
    if not isinstance(repo, Path):
        message = "verification repository must be a Path"
        raise TypeError(message)
    environment = without_git_location(env)
    return _steps_engine_call("verify", lambda: runner.run_audit(repo, env=environment))


def _steps_engine_call(stage: str, action: Callable[[], _EngineValue]) -> _EngineValue:
    try:
        return action()
    except (TypeError, KeyError, AttributeError) as error:
        raise engine_error(stage, error) from error


def engine_error(stage: str, error: BaseException) -> BlueprintError:
    """Preserve engine diagnostics when translating a failure at the upgrade boundary."""
    wrapped = BlueprintError(f"upgrade {stage} failed: {type(error).__name__}: {str(error)[:500]}")
    for note in getattr(error, "__notes__", ()):
        wrapped.add_note(note)
    return wrapped


def convergence_problems(repo: Path, filenames: tuple[str, ...], judge: Callable[[Path], list[str]]) -> tuple[str, ...]:
    """Read-only best-effort lock/tag and render checks for an empty migration plan; `judge` names the render's differences."""
    problems: list[str] = []
    for filename in filenames:
        problems.extend(_steps_lock_drift(repo, filename))
    if drift := _steps_fixable_render_drift(repo, judge):
        problems.append(f"render is out of date: run blueprint gate render ({'; '.join(drift[:5])})")
    return tuple(problems)


def _steps_fixable_render_drift(repo: Path, judge: Callable[[Path], list[str]]) -> list[str]:
    adopted = (
        bool(config.state_files(repo))
        or agents_block.on(repo)
        or any(
            path.is_file()
            for folder in (render.FOLDER, parts_folder.LEGACY)
            for pattern in ("*.just", "modules/*.just", parts_folder.STEP_INPUTS)
            for path in sorted((repo / folder).glob(pattern))
        )
    )
    if not adopted:
        return []
    found = judge(repo)
    if not found or any("agent-doc templates unavailable:" in line or line.lstrip().startswith("cannot ") for line in found):
        return []
    parts = set(render.parts(repo))
    modules = {node_gate.module_justfile(folder) for folder in module_parts.own_folders(repo)}
    agent_lines = {line.strip() for line in (*agents_block.drift(repo), *values.drift(repo)) if agents_block.NO_TEMPLATES not in line}
    return [line for line in found if _steps_render_fixable(line, parts, modules, agent_lines)]


def _steps_render_fixable(line: str, parts: set[str], modules: set[str], agent_lines: set[str]) -> bool:
    path, _separator, reason = line.strip().partition(": ")
    if line.strip() in agent_lines:
        return True
    if path in parts:
        return reason == "missing" or reason.startswith("differs from what the blueprint renders")
    if path in render.JUSTFILES:
        return reason.startswith("does not ")
    if path in modules:
        return reason.startswith("missing (`blueprint gate render` creates it)")
    if path.startswith("docs/agents/"):
        return reason in {"missing", "outdated: run blueprint gate render", "no longer rendered"}
    return reason == "no stack of this repo renders it"


def _steps_lock_drift(repo: Path, filename: str) -> list[str]:
    data = _steps_manifest(repo / filename)
    sources = shelf_sources.sources(data)
    sources = {name: source for name, source in sources.items() if source.get("git") == shelf_sources.canonical_url()}
    if not sources:
        return []
    owner = lock_owners(repo, (filename,))[0]
    lock = repo / owner / uv_tool.LOCK
    if not lock.is_file():
        return [f"lock is missing: run uv lock in {owner}"]
    try:
        packages = _steps_manifest(lock).get("package", [])
    except (ValueError, OSError) as error:
        return [f"lock is unreadable: run uv lock in {owner} ({error})"]
    if not isinstance(packages, list):
        return [f"lock is malformed: run uv lock in {owner}"]
    stale = [name for name, source in sources.items() if not _steps_locked_source(name, source, packages)]
    return [f"lock is stale: run uv lock in {owner} ({', '.join(stale)})"] if stale else []


def _steps_locked_source(name: str, source: dict[str, object], packages: list[object]) -> bool:
    matches: list[dict[str, list[str]]] = []
    present = False
    for package in packages:
        if not isinstance(package, dict) or canonical_name(str(package.get("name", ""))) != canonical_name(name):
            continue
        present = True
        git = toml_table(package, "source").get("git")
        if not isinstance(git, str):
            continue
        parsed = urlsplit(git.removeprefix("git+"))
        repository = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/").removesuffix(".git")
        query = parse_qs(parsed.query)
        if repository == source.get("git") and query.get("subdirectory", [""]) == [source.get("subdirectory", "")]:
            matches.append(query)
    return not present or (bool(matches) and all(query.get("tag") == [source.get("tag")] for query in matches))
