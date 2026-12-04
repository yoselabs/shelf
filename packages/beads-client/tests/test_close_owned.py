"""``Bd.close_owned`` and the other 0.9.0 additions, over the scripted bd."""

from __future__ import annotations

import json
import os
import sys
from typing import TYPE_CHECKING

import pytest

from beads_client import Bd, BdError, Bead, CloseOutcome, subprocess_runner

if TYPE_CHECKING:
    from beads_client.testing import Script


def shown(status: str, assignee: str) -> str:
    return json.dumps([{"id": "zz-1", "title": "t", "status": status, "assignee": assignee}])


def test_closes_a_bead_the_caller_holds(bd: Bd, script: Script) -> None:
    script.say(shown("in_progress", "tester")).say("[]").say("[]")
    result = bd.close_owned("zz-1", "done", if_assignee="tester")
    assert result.outcome is CloseOutcome.CLOSED
    assert script.calls[-1][3:5] == ["close", "zz-1"]


def test_a_closed_bead_is_not_closed_twice(bd: Bd, script: Script) -> None:
    script.say(shown("closed", "tester"))
    assert bd.close_owned("zz-1", "done", if_assignee="tester").outcome is CloseOutcome.ALREADY_CLOSED
    assert len(script.calls) == 1


def test_another_holder_loses_the_claim_and_is_named(bd: Bd, script: Script) -> None:
    script.say(shown("in_progress", "other"))
    result = bd.close_owned("zz-1", "done", if_assignee="tester")
    assert (result.outcome, result.assignee) == (CloseOutcome.CLAIM_LOST, "other")


def test_a_missing_bead(bd: Bd, script: Script) -> None:
    script.say(err="Issue zz-1 not found", code=1)
    assert bd.close_owned("zz-1", "done", if_assignee="tester").outcome is CloseOutcome.MISSING


def test_a_deleted_bead_between_read_and_close_is_missing(bd: Bd, script: Script) -> None:
    script.say(shown("in_progress", "tester")).say(err='resolving zz-1: no issue found matching "zz-1"', code=1)
    assert bd.close_owned("zz-1", "done", if_assignee="tester").outcome is CloseOutcome.MISSING


def test_a_stale_fence_is_claim_lost(bd: Bd, script: Script) -> None:
    script.say(shown("in_progress", "tester")).say(err="assignee mismatch", code=13)
    assert bd.close_owned("zz-1", "done", if_assignee="tester").outcome is CloseOutcome.CLAIM_LOST


def test_bd_refusing_the_close_is_blocked_with_its_words(bd: Bd, script: Script) -> None:
    script.say(shown("in_progress", "tester")).say("[]").say(err="cannot close zz-1: 1 open child issue(s)", code=1)
    result = bd.close_owned("zz-1", "done", if_assignee="tester")
    assert result.outcome is CloseOutcome.BLOCKED
    assert "open child" in result.detail


def test_any_other_failure_raises(bd: Bd, script: Script) -> None:
    script.say(shown("in_progress", "tester")).say("[]").say(err="boom", code=1)
    with pytest.raises(BdError):
        bd.close_owned("zz-1", "done", if_assignee="tester")


def test_unclaiming_a_closed_bead_raises_closed(bd: Bd, script: Script) -> None:
    script.say(err="cannot unclaim closed issue zz-1", code=1)
    with pytest.raises(BdError) as caught:
        bd.unclaim("zz-1", if_assignee="tester")
    assert caught.value.kind == "closed"


def test_lease_expired() -> None:
    lapsed = Bead("a", lease_expires_at="2026-01-01T00:00:00+00:00")
    assert lapsed.lease_expired(1_800_000_000.0)
    assert not lapsed.lease_expired(1_700_000_000.0)
    assert not Bead("a").lease_expired(1_800_000_000.0)
    with pytest.raises(ValueError, match="soon"):
        Bead("a", lease_expires_at="soon").lease_expired(1_800_000_000.0)


def test_the_child_never_sees_bds_location_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("BEADS_DIR", "BEADS_DB", "BD_DB"):
        monkeypatch.setenv(name, "/elsewhere")
    monkeypatch.setenv("KEPT", "yes")
    code = "import os,json;print(json.dumps({k: os.environ.get(k) for k in ('BEADS_DIR','BEADS_DB','BD_DB','KEPT')}))"

    run = subprocess_runner([sys.executable, "-c", code], None, env=dict(os.environ))
    assert json.loads(run.out) == {"BEADS_DIR": None, "BEADS_DB": None, "BD_DB": None, "KEPT": "yes"}
    assert os.environ["BEADS_DIR"] == "/elsewhere"
