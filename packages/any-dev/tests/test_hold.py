"""hold: the kernel refuses every foreign claim on the address, and the walk goes past a number somebody listens on."""

from __future__ import annotations

import errno
import socket
import sys
from typing import TYPE_CHECKING

import pytest
from stream_proc import stop_tree

from any_dev import WALK, NoPortError, hold, preferred_port, spawn_with_socket

if TYPE_CHECKING:
    from tests.conftest import Yard  # pyrefly: ignore[missing-import]


def _own_number(name: str) -> int:
    """A number for this test only (its own preferred port), so parallel tests start their walk apart."""
    return preferred_port("any-dev-tests", name, "hold")


def _serve(yard: Yard, sock: socket.socket) -> None:
    yard.child(spawn_with_socket([sys.executable, yard.child_server, "serve", "{fd}"], sock))


@pytest.mark.parametrize("option", ["plain", "reuseaddr", "reuseport"])
def test_a_foreign_bind_on_the_held_address_is_refused(yard: Yard, option: str) -> None:
    sock = yard.keep(hold(_own_number("refused")))
    port = sock.getsockname()[1]
    assert yard.foreign_bind("127.0.0.1", port, option) == "refused EADDRINUSE"


def test_a_foreign_wildcard_listener_beside_the_hold_never_gets_a_loopback_client(yard: Yard) -> None:
    """Measured on macOS 27.2: 0.0.0.0:P with SO_REUSEADDR binds beside the hold, and 127.0.0.1:P still goes to the holder."""
    sock = yard.keep(hold(_own_number("wildcard-after")))
    port = sock.getsockname()[1]
    _serve(yard, sock)
    assert yard.foreign_listener("0.0.0.0", port) == port
    assert yard.get(port) == "holder-ok"


def test_a_wildcard_listener_that_was_there_first_keeps_its_loopback_clients(yard: Yard) -> None:
    """A wildcard listener first: the kernel would let the hold sit beside it and take its loopback clients, so hold walks on."""
    taken = yard.foreign_listener("0.0.0.0")
    sock = yard.keep(hold(taken))
    assert sock.getsockname()[1] > taken
    assert yard.get(taken) == "foreign-ok"


def test_a_preferred_port_a_foreign_process_listens_on_gives_the_next_number(yard: Yard) -> None:
    taken = yard.foreign_listener("127.0.0.1")
    sock = yard.keep(hold(taken))
    assert taken < sock.getsockname()[1] < taken + WALK


def test_a_preferred_port_bound_but_not_yet_listening_gives_the_next_number(yard: Yard) -> None:
    """A number bound by another socket that never listens is not ours to take: the probe or the bind refuses it and the walk goes on."""
    first = yard.keep(socket.socket())
    first.bind(("127.0.0.1", 0))
    taken = first.getsockname()[1]
    assert yard.keep(hold(taken, walk=2)).getsockname()[1] == taken + 1


def test_a_walk_with_no_free_number_says_so(yard: Yard) -> None:
    taken = yard.foreign_listener("127.0.0.1")
    with pytest.raises(NoPortError, match=str(taken)):
        hold(taken, walk=1)


@pytest.mark.parametrize(("preferred", "walk"), [(0, 4), (65536, 4), (21000, 0)])
def test_a_preferred_port_or_walk_out_of_range_is_refused(preferred: int, walk: int) -> None:
    with pytest.raises(ValueError, match="walk"):
        hold(preferred, walk=walk)


def test_the_hold_is_listening_and_non_inheritable_until_handed_over(yard: Yard) -> None:
    sock = yard.keep(hold(_own_number("inherit")))
    assert sock.getsockname()[0] == "127.0.0.1"
    assert not sock.get_inheritable()
    probe = yard.keep(socket.create_connection(sock.getsockname(), timeout=5))
    assert probe.getpeername() == sock.getsockname()


def test_the_port_stays_held_while_its_child_dies_and_is_replaced(yard: Yard) -> None:
    sock = yard.keep(hold(_own_number("restart")))
    port = sock.getsockname()[1]
    first = spawn_with_socket([sys.executable, yard.child_server, "serve", "{fd}"], sock)
    assert yard.get(port) == "holder-ok"
    stop_tree(first)
    assert yard.foreign_bind("127.0.0.1", port, "reuseaddr") == "refused EADDRINUSE"
    _serve(yard, sock)
    assert yard.get(port) == "holder-ok"


def test_ipv6_loopback_is_a_separate_address_the_hold_does_not_cover(yard: Yard) -> None:
    """A foreign process can bind [::1]:P beside the hold (macOS 27.2) and `localhost` tries ::1 first: why every url spells 127.0.0.1."""
    sock = yard.keep(hold(_own_number("ipv6-open")))
    outcome = yard.foreign_bind("::1", sock.getsockname()[1], "plain")
    assert outcome in {"bound", f"refused {errno.errorcode[errno.EADDRNOTAVAIL]}"}, outcome
    if outcome != "bound":
        pytest.skip("this host has no IPv6 loopback")


def test_an_ipv6_guard_is_not_installed_because_it_stalls_clients_instead_of_refusing_them(yard: Yard) -> None:
    """Scenario 3, measured on macOS 27.2: a bound, non-listening [::1]:P refuses foreign binds but black-holes a ::1 client.

    Without the guard a ::1 client is refused at once and falls back to IPv4. With it the client waits out its whole connect
    timeout first (7.8 s of an 8 s timeout, against 0.02 s without), so `hold` installs none.
    """
    sock = yard.keep(hold(_own_number("ipv6-guard")))
    port = sock.getsockname()[1]
    client = yard.keep(socket.socket(socket.AF_INET6))
    client.settimeout(0.5)
    try:
        client.connect(("::1", port))
    except ConnectionRefusedError:
        pass
    except OSError as exc:  # no IPv6 loopback here
        pytest.skip(f"this host has no IPv6 loopback: {exc}")
    guard = yard.keep(socket.socket(socket.AF_INET6))
    guard.bind(("::1", port))
    stalled = yard.keep(socket.socket(socket.AF_INET6))
    stalled.settimeout(0.5)
    with pytest.raises(OSError, match="timed out") as stalled_for:
        stalled.connect(("::1", port))
    assert not isinstance(stalled_for.value, ConnectionRefusedError)
