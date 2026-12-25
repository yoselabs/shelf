"""The shelf's own manifests, discovered at the current tag, hold nothing to migrate: every `any-*` member is a workspace member."""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path

import pytest
from blueprint import shelf_discovery

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("discovery attempted a subprocess or network call")

    for name in ("Popen", "run", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, forbidden)
    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, forbidden)


def test_real_repository_manifests_do_not_propose_changes_to_workspace_members(offline: None) -> None:
    entries = shelf_discovery.discover(ROOT, "blueprint-v0.0.0")
    assert entries == ()
