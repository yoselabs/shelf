"""One service of a running session: its held socket, its child, and the :class:`any_proc.supervise.Supervisor` that keeps it."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from any_proc.supervise import Child, Health, Supervisor, rotate_log
from child_env import build_env
from stream_proc import MeasuredPopen, proc_start, spawn_leader, stop_tree

from any_dev.edits import Edits
from any_dev.handoff import spawn_with_socket
from any_dev.hold import hold
from any_dev.ports import preferred_port
from any_dev.ready import POLL, probe_ready
from any_dev.record import Row
from any_dev.spec import LOOPBACK, PORT, url_variable

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable, Mapping

    from any_dev.layout import Layout
    from any_dev.spec import Service
    from any_dev.watcher import Watcher


class TreeChild:
    """A service's ``Popen`` as the supervisor's :class:`Child`: stopping it stops the whole tree, not only the leader."""

    def __init__(self, popen: MeasuredPopen) -> None:
        self.popen = popen

    def poll(self) -> int | None:
        return self.popen.poll()

    def terminate(self) -> None:
        stop_tree(self.popen)

    def kill(self) -> None:
        stop_tree(self.popen, grace=0.0)

    def wait(self, timeout: float | None = None) -> int:
        return self.popen.wait(timeout)


class Running:
    """A service of the session. An ``fd`` service holds its socket for the session's whole life; a ``port`` one only reserves a number;
    a worker (``none``) has neither and no url."""

    def __init__(
        self,
        service: Service,
        layout: Layout,
        *,
        session: str,
        environ: Mapping[str, str],
        urls: Mapping[str, str],
        watcher: Watcher,
        sleep: Callable[[float], None],
    ) -> None:
        self.service = service
        self.url: str | None = None
        self._layout = layout
        self._session = session
        self._environ = environ
        self._urls = urls
        self._watcher = watcher
        self._port = 0
        self._sock: socket.socket | None = None
        self._child: TreeChild | None = None
        self._edits = Edits(layout.root, service.restart_on)
        self.supervisor = Supervisor(self._spawn, self._probe, sleep=sleep, startup_timeout=service.start_timeout, poll_interval=POLL)

    def claim(self) -> None:
        """An ``fd`` service binds its socket now, so its url is known and nothing else can take the port."""
        if self.service.listen == "fd":
            self._sock = hold(self._preferred())
            self._set_port(self._sock.getsockname()[1])

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    @property
    def pid(self) -> int | None:
        """The leader of the current child while it runs, else None."""
        return self._child.popen.pid if self._child is not None and self._child.poll() is None else None

    def edited(self) -> bool:
        """True once after a file of ``restart_on`` was saved and then held still; always False for a service that watches none."""
        return bool(self.service.restart_on) and self._edits.settled()

    def row(self) -> Row:
        pid = self.pid
        return Row(
            name=self.service.name,
            ready=self.service.ready,
            primary=self.service.primary,
            log=str(self._layout.log(self.service.name)),
            url=self.url,
            state=self.supervisor.state.value,
            pid=pid,
            start=proc_start(pid) if pid is not None else None,
            reason=self.supervisor.reason,
        )

    def _preferred(self) -> int:
        layout = self._layout
        return self._port or preferred_port(layout.repo, layout.root, self.service.name)

    def _set_port(self, port: int) -> None:
        self._port = port
        self.url = f"http://{LOOPBACK}:{port}/"

    def _spawn(self) -> Child:
        service, layout = self.service, self._layout
        self._edits.rebase()  # a start, a restart or a respawn takes the files as they are: earlier saves are served
        if service.listen == "port":
            reservation = hold(self._preferred())  # the number is only reserved: Vite and its kind take a number, not a socket
            self._set_port(reservation.getsockname()[1])
            reservation.close()
        env = build_env(
            self._environ,
            allow=service.env_pass,
            extra={
                "DEV_SESSION": self._session,
                **({"PORT": str(self._port)} if service.listen != "none" else {}),
                **{url_variable(need): self._urls[need] for need in service.needs},
            },
        )
        log = layout.log(service.name)
        log.parent.mkdir(parents=True, exist_ok=True)
        rotate_log(log)
        cwd = layout.root / service.cwd
        with log.open("wb") as out:
            if self._sock is not None:
                popen = spawn_with_socket(service.command, self._sock, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT)
            else:
                argv = [part.replace(PORT, str(self._port)) for part in service.command]
                popen = spawn_leader(argv, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT)
        self._child = TreeChild(popen)
        if (start := proc_start(popen.pid)) is not None:
            self._watcher.register(popen.pid, start)
        return self._child

    def _probe(self) -> Health:
        if self.service.ready is None:
            return Health("up")  # a worker has nothing to answer: it is up while its process runs, and the supervisor sees it exit
        return probe_ready(self._port, self.service.ready)
