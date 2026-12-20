"""The spec loader refuses, before anything starts, every command that could listen beyond the held 127.0.0.1 address."""

from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

import pytest

from any_dev.spec import SpecError, load_spec

if TYPE_CHECKING:
    from pathlib import Path

API = '[[service]]\nname = "api"\nready = "/healthz"\ncommand = ["python", "serve.py", "--fd", "{fd}"]\n'


def _load(tmp_path: Path, text: str):
    path = tmp_path / "dev.toml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return load_spec(path)


def _service(command: str, *, extra: str = "") -> str:
    return f'[[service]]\nname = "api"\nready = "/healthz"\ncommand = {command}\n{extra}'


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ('["uvicorn", "app:app", "--host", "0.0.0.0", "--fd", "{fd}"]', "beyond 127.0.0.1"),
        ('["uvicorn", "app:app", "--host=0.0.0.0", "--fd", "{fd}"]', "beyond 127.0.0.1"),
        ('["vite", "--host", "--port", "{port}"]', "bare --host"),
        ('["vite", "--port", "{port}", "--host"]', "bare --host"),
        ('["vite", "--host=", "--port", "{port}"]', "--host must be 127.0.0.1"),
        ('["vite", "--host", "::", "--port", "{port}"]', "--host must be 127.0.0.1"),
        ('["vite", "--port", "{port}", "--config", "host: true"]', "beyond 127.0.0.1"),
        ('["serve", "--url", "http://localhost:{port}"]', "localhost"),
        ('["serve", "--host", "LocalHost", "--port", "{port}"]', "localhost"),
        ('["python", "serve.py"]', "has neither"),
        ('["python", "serve.py", "--fd", "{fd}", "--port", "{port}"]', "not both"),
        ('["pnpm", "exec", "vite", "--fd", "{fd}"]', "drops the inherited descriptor"),
        ('["pnpm", "exec", "vite", "--fd={fd}"]', "drops the inherited descriptor"),
        ('["/opt/bin/npx", "vite", "--fd", "{fd}"]', "drops the inherited descriptor"),
    ],
)
def test_a_command_that_could_listen_beyond_the_held_address_is_refused(tmp_path: Path, command: str, reason: str) -> None:
    with pytest.raises(SpecError, match=reason):
        _load(tmp_path, _service(command))


@pytest.mark.parametrize(
    "text",
    [
        _service('["python", "s.py", "--fd", "{fd}"]', extra='ready = "http://localhost/x"\n'),
        _service('["python", "s.py", "--fd", "{fd}"]', extra="surprise = 1\n"),
        _service('["python", "s.py", "--fd", "{fd}"]', extra='cwd = "../x"\n'),
        _service('["python", "s.py", "--fd", "{fd}"]', extra='needs = ["web"]\n'),
        API + API,
        API + '[[service]]\nname = "Api"\nready = "/h"\ncommand = ["x", "{fd}"]\n',
        API + '[[service]]\nname = "a"\nready = "/h"\nprimary = true\ncommand = ["x", "{fd}"]\n' * 2,
        "",
        API + "[session]\nmax_rss_mb = 0\n",
        API + '[session]\nbefore = "seed.sh"\n',
        API + 'restart_on = "src/*.py"\n',
        API + 'restart_on = ["../x/*.py"]\n',
        API + 'restart_on = ["/abs/*.py"]\n',
    ],
)
def test_a_malformed_spec_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(SpecError):
        _load(tmp_path, text)


def test_needs_that_form_a_cycle_are_refused(tmp_path: Path) -> None:
    text = (
        '[[service]]\nname = "a"\nready = "/h"\nneeds = ["b"]\ncommand = ["x", "{fd}"]\n'
        '[[service]]\nname = "b"\nready = "/h"\nneeds = ["a"]\ncommand = ["x", "{fd}"]\n'
    )
    with pytest.raises(SpecError, match="cycle"):
        _load(tmp_path, text)


def test_a_good_spec_loads_in_start_order(tmp_path: Path) -> None:
    spec = _load(
        tmp_path,
        """
        [[service]]
        name = "web"
        cwd = "frontend"
        command = ["pnpm", "exec", "vite", "--host", "127.0.0.1", "--port", "{port}", "--strictPort"]
        ready = "/"
        needs = ["api"]
        primary = true

        [[service]]
        name = "api"
        command = ["uv", "run", "uvicorn", "app:app", "--fd", "{fd}"]
        ready = "/healthz"
        start_timeout = 5

        [session]
        before = ["python3", "seed.py"]
        max_rss_mb = 4096
        """,
    )
    assert [s.name for s in spec.services] == ["api", "web"]
    api, web = spec.services
    assert (api.listen, web.listen, web.primary, web.env_name, api.start_timeout) == ("fd", "port", True, "DEV_WEB_URL", 5.0)
    assert (spec.before, spec.max_rss_mb) == (("python3", "seed.py"), 4096)


def test_restart_on_is_a_list_of_globs_of_the_worktree(tmp_path: Path) -> None:
    spec = _load(tmp_path, API + 'restart_on = ["backend/src/**/*.py", "pyproject.toml"]\n')
    assert spec.services[0].restart_on == ("backend/src/**/*.py", "pyproject.toml")


WORKER = '[[service]]\nname = "jobs"\ncommand = ["python", "worker.py"]\n'


def test_a_service_with_no_fd_port_or_ready_is_a_worker(tmp_path: Path) -> None:
    (job,) = _load(tmp_path, WORKER + 'restart_on = ["jobs/*.py"]\n').services
    assert (job.listen, job.ready, job.restart_on) == ("none", None, ("jobs/*.py",))


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (_service('["python", "worker.py"]'), "has neither"),
        ('[[service]]\nname = "api"\ncommand = ["python", "s.py", "--fd", "{fd}"]\n', "ready must be a path"),
        (WORKER + "primary = true\n", "no address to open"),
        (WORKER + API.replace('"api"', '"web"') + 'needs = ["jobs"]\n', "has no address"),
    ],
)
def test_a_worker_has_no_address_so_nothing_may_ask_for_one(tmp_path: Path, text: str, reason: str) -> None:
    with pytest.raises(SpecError, match=reason):
        _load(tmp_path, text)
