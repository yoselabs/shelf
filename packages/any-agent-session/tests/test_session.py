"""Who runs this process: each row is an environment and the files an agent left, and the label a reader gets."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from any_agent_session import Session, current
from any_agent_session.session import TITLE_MAX, clean

if TYPE_CHECKING:
    from pathlib import Path

CLAUDE_ID = "7e30e21f-4ede-493b-bfb2-252639e0ad52"
CODEX_ID = "01a23d00-b662-70f3-8854-98d1f173ac5e"


def test_title_cleaning_removes_terminal_sequences_and_keeps_local_policy() -> None:
    assert clean("\x1b[31mFix:\x1b[0m the\x00gate\nnow") == "Fix - the gate now"
    assert clean("x" * 61) == "x" * 59 + "…"
    assert clean("x" * 60) == "x" * 60


def _transcript(home: Path, lines: list[dict[str, str]], project: str = "-repo") -> Path:
    path = home / ".claude" / "projects" / project / f"{CLAUDE_ID}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def _codex_index(home: Path, rows: list[dict[str, str]]) -> None:
    path = home / ".codex" / "session_index.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def _who(home: Path, env: dict[str, str]) -> Session:
    return current(env, home=home, user="denis", host="mac")


def test_claude_session_is_named_by_its_sidebar_title(tmp_path: Path) -> None:
    _transcript(
        tmp_path,
        [
            {"type": "ai-title", "aiTitle": "Auto title"},
            {"type": "custom-title", "customTitle": "Old name"},
            {"type": "user", "message": "hi"},
            {"type": "custom-title", "customTitle": "Gate locking behavior"},
        ],
    )
    who = _who(tmp_path, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID})
    assert (who.agent, who.id, who.title) == ("claude", CLAUDE_ID, "Gate locking behavior")
    assert who.label() == 'Claude session "Gate locking behavior" (7e30e21f)'


def test_claude_session_without_a_custom_title_uses_the_ai_title(tmp_path: Path) -> None:
    _transcript(tmp_path, [{"type": "ai-title", "aiTitle": "Rename write_log"}])
    assert _who(tmp_path, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID}).title == "Rename write_log"


def test_claude_config_dir_moves_the_transcripts(tmp_path: Path) -> None:
    moved = tmp_path / "elsewhere"
    path = moved / "projects" / "-repo" / f"{CLAUDE_ID}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"type": "custom-title", "customTitle": "Moved"}) + "\n", encoding="utf-8")
    env = {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID, "CLAUDE_CONFIG_DIR": str(moved)}
    assert _who(tmp_path, env).title == "Moved"


def test_claude_session_with_no_transcript_is_named_by_its_id(tmp_path: Path) -> None:
    who = _who(tmp_path, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID})
    assert (who.agent, who.title, who.problem) == ("claude", "", "")
    assert who.label() == "Claude session 7e30e21f"


def test_a_title_is_one_short_line_without_colons(tmp_path: Path) -> None:
    _transcript(tmp_path, [{"type": "custom-title", "customTitle": "Fix: the gate\nand " + "x" * 200}])
    title = _who(tmp_path, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID}).title
    assert "\n" not in title
    assert ":" not in title
    assert title.startswith("Fix - the gate and x")
    assert len(title) <= 60


@given(st.text())
def test_a_cleaned_title_is_one_short_colon_free_line_and_stays_so(title: str) -> None:
    once = clean(title)
    assert clean(once) == once
    assert len(once) <= TITLE_MAX
    assert ":" not in once
    assert not any(ch.isspace() and ch != " " for ch in once)


def test_a_corrupt_transcript_falls_back_to_the_id_and_says_why(tmp_path: Path) -> None:
    path = _transcript(tmp_path, [])
    path.write_bytes(b'{"type": "custom-title", "customTitle": \n\xff\xfe not json')
    who = _who(tmp_path, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID})
    assert (who.agent, who.title) == ("claude", "")


def test_an_unreadable_transcript_falls_back_to_the_id_and_says_why(tmp_path: Path) -> None:
    path = _transcript(tmp_path, [])
    path.unlink()
    path.mkdir()  # a directory where the file should be: opening it fails
    who = _who(tmp_path, {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID})
    assert (who.agent, who.title) == ("claude", "")
    assert who.problem


def test_a_codex_thread_is_named_by_its_latest_index_name(tmp_path: Path) -> None:
    _codex_index(
        tmp_path,
        [
            {"id": CODEX_ID, "thread_name": "First name"},
            {"id": "other", "thread_name": "Someone else"},
            {"id": CODEX_ID, "thread_name": "Guardian review"},
        ],
    )
    who = _who(tmp_path, {"CODEX_THREAD_ID": CODEX_ID})
    assert (who.agent, who.title) == ("codex", "Guardian review")
    assert who.label() == 'Codex thread "Guardian review" (01a23d00)'


def test_an_unnamed_codex_thread_is_named_by_its_id(tmp_path: Path) -> None:
    _codex_index(tmp_path, [{"id": "other", "thread_name": "Someone else"}])
    assert _who(tmp_path, {"CODEX_THREAD_ID": CODEX_ID}).label() == "Codex thread 01a23d00"


def test_codex_home_moves_the_index(tmp_path: Path) -> None:
    moved = tmp_path / "codex-home"
    moved.mkdir()
    (moved / "session_index.jsonl").write_text(json.dumps({"id": CODEX_ID, "thread_name": "Moved"}) + "\n", encoding="utf-8")
    assert _who(tmp_path, {"CODEX_THREAD_ID": CODEX_ID, "CODEX_HOME": str(moved)}).title == "Moved"


def test_codex_started_from_claude_is_codex(tmp_path: Path) -> None:
    """Codex inherits the Claude session's variables when Claude delegates to it: the innermost agent is Codex."""
    _transcript(tmp_path, [{"type": "custom-title", "customTitle": "The Claude session"}])
    _codex_index(tmp_path, [{"id": CODEX_ID, "thread_name": "The Codex thread"}])
    env = {"CLAUDE_CODE_SESSION_ID": CLAUDE_ID, "CODEX_THREAD_ID": CODEX_ID}
    assert _who(tmp_path, env).title == "The Codex thread"


@pytest.mark.parametrize(
    ("env", "label"),
    [
        ({"CI": "true"}, "CI run (denis@mac)"),
        ({"CI": "1", "GITHUB_ACTIONS": "true"}, "CI run (denis@mac)"),
        ({"CODEX_CI": "1"}, "manual run (denis@mac)"),
        ({"CI": ""}, "manual run (denis@mac)"),
        ({"CI": "false"}, "manual run (denis@mac)"),
        ({}, "manual run (denis@mac)"),
    ],
)
def test_outside_an_agent_the_run_is_ci_or_manual(tmp_path: Path, env: dict[str, str], label: str) -> None:
    assert _who(tmp_path, env).label() == label
