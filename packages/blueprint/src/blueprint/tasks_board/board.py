"""Render the beads backlog as one self-contained HTML board: what is ready now, and what each closed bead opens up.

Serves the page on 127.0.0.1 from `bd list --all --json --limit 0`, re-read per request (cached 2 s);
the page polls /data every 5 s (inline CSS and JS, no network). Per epic, every open bead
hangs under the open beads that block it, so closing one visibly unlocks its children; roots are the beads ready now. Stdlib only,
no repo-specific ids. `bd` runs in the working directory with the caller's environment, so BEADS_DIR (a worktree pointing at the
main checkout's database) reaches it.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import signal
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Required, TypedDict

from blueprint.tasks_board import listen

if TYPE_CHECKING:
    from collections.abc import Callable

PID_FILE = Path(".cache/tasks-board.pid")
URL_FILE = Path(".cache/tasks-board.url")
_STATUS_ORDER = ("in_progress", "open", "blocked", "deferred", "closed")
_QUESTION_MARK = "owner decision"
_QUESTION_LABEL = "needs-owner"
_DESCRIPTION_LINES = 6
_ALL = "all"


class _RoadmapIssue(TypedDict, total=False):
    """The fields of a `bd list --json` issue this page reads."""

    id: Required[str]
    title: str
    description: str | None
    notes: str | None
    status: str
    priority: int
    issue_type: str
    labels: list[str] | None
    parent: str | None
    dependencies: list[dict[str, str]] | None
    closed_at: str | None
    close_reason: str | None


_ASSETS = Path(__file__).resolve().parent
_BOARD_CLOSED = 10


def _roadmap_index(issues: list[_RoadmapIssue]) -> dict[str, _RoadmapIssue]:
    return {i["id"]: i for i in issues}


def _roadmap_blockers(issue: _RoadmapIssue) -> list[str]:
    return [d["depends_on_id"] for d in issue.get("dependencies") or [] if d.get("type") == "blocks"]


def _roadmap_descendants(issues: list[_RoadmapIssue], epic_id: str) -> list[_RoadmapIssue]:
    kids: dict[str, list[_RoadmapIssue]] = {}
    for issue in issues:
        parent = issue.get("parent")
        if parent:
            kids.setdefault(parent, []).append(issue)
    found: list[_RoadmapIssue] = []
    seen = {epic_id}
    pending = [epic_id]
    while pending:
        for child in kids.get(pending.pop(), []):
            if child["id"] not in seen:
                seen.add(child["id"])
                found.append(child)
                pending.append(child["id"])
    return found


def _roadmap_open_blockers(issue: _RoadmapIssue, by_id: dict[str, _RoadmapIssue]) -> list[str]:
    return [b for b in _roadmap_blockers(issue) if b in by_id and by_id[b].get("status") != "closed"]


def _roadmap_status(issue: _RoadmapIssue, by_id: dict[str, _RoadmapIssue]) -> str:
    status = issue.get("status", "")
    if status == "open" and _roadmap_open_blockers(issue, by_id):
        return "blocked"
    return status


def _roadmap_wants_owner(issue: _RoadmapIssue) -> bool:
    text = f"{issue.get('title', '')}\n{issue.get('description') or ''}".lower()
    return issue.get("status") != "closed" and (_QUESTION_MARK in text or _QUESTION_LABEL in (issue.get("labels") or []))


def _roadmap_owner_hint(issue: _RoadmapIssue) -> str:
    lines = [ln.strip() for ln in (issue.get("notes") or "").splitlines() if _QUESTION_MARK in ln.lower()]
    return lines[-1] if lines else ""


def _roadmap_attrs(issue: _RoadmapIssue, status: str, *, ready: bool) -> str:
    esc = html.escape
    labels = " ".join(c for c in issue.get("labels") or [])
    text = f"{issue['id']} {issue.get('title', '')}".lower()
    shown = "open" if status == "blocked" else status
    return (
        f'data-status="{esc(shown)}" data-ready="{int(ready)}" data-pri="{esc(str(issue.get("priority", "")))}" '
        f'data-labels="{esc(" " + labels + " ")}" data-text="{esc(text)}"'
    )


def _roadmap_bead(issue: _RoadmapIssue, status: str, *, ready: bool) -> str:
    esc = html.escape
    chips = "".join(f'<span class="chip">{esc(c)}</span>' for c in issue.get("labels") or [])
    badge = '<span class="ready">READY NOW</span>' if ready else ""
    description = "\n".join((issue.get("description") or "").splitlines()[:_DESCRIPTION_LINES])
    hint = _roadmap_owner_hint(issue)
    detail = esc(description) + (f'\n<span class="hint">{esc(hint)}</span>' if hint else "")
    if issue.get("status") == "closed" and issue.get("close_reason"):
        detail += f"\nclosed: {esc(issue.get('close_reason') or '')}"
    return (
        f'<div class="row s-{status}" data-bead="{esc(issue["id"])}" {_roadmap_attrs(issue, status, ready=ready)}>{badge}'
        f'<span class="pri">P{esc(str(issue.get("priority", "?")))}</span>'
        f'<span class="id">{esc(issue["id"])}</span><span class="status">{esc(status)}</span> '
        f"{esc(issue.get('title', ''))}{chips}</div>"
        f'<div class="detail">{detail}</div>'
    )


def _roadmap_tree(scope: list[_RoadmapIssue], by_id: dict[str, _RoadmapIssue]) -> str:
    open_beads = [i for i in scope if i.get("status") != "closed"]
    in_scope = {i["id"] for i in open_beads}
    children: dict[str, list[_RoadmapIssue]] = {}
    roots: list[_RoadmapIssue] = []
    for issue in open_beads:
        parents = [b for b in _roadmap_open_blockers(issue, by_id) if b in in_scope]
        for parent in parents:
            children.setdefault(parent, []).append(issue)
        if not parents:
            roots.append(issue)
    shown: set[str] = set()

    def walk(issue: _RoadmapIssue, path: frozenset[str]) -> str:
        bead_id = issue["id"]
        if bead_id in shown or bead_id in path:
            return f'<li class="bead"><div class="again">{html.escape(bead_id)}: shown above</div></li>'
        shown.add(bead_id)
        status = _roadmap_status(issue, by_id)
        inner = "".join(walk(c, path | {bead_id}) for c in children.get(bead_id, []))
        sub = f'<ul class="tree">{inner}</ul>' if inner else ""
        ready = not _roadmap_open_blockers(issue, by_id)
        return f'<li class="bead">{_roadmap_bead(issue, status, ready=ready)}{sub}</li>'

    parts = [walk(r, frozenset()) for r in roots]
    # A blocker cycle has no root: surface whatever the walk never reached rather than hide it.
    stray = [i for i in open_beads if i["id"] not in shown]
    parts += [walk(i, frozenset()) for i in stray]
    return f'<ul class="tree top">{"".join(parts)}</ul>' if parts else "<p>Nothing open.</p>"


def _roadmap_closed(scope: list[_RoadmapIssue]) -> str:
    done = sorted((i for i in scope if i.get("status") == "closed"), key=lambda i: i.get("closed_at") or "", reverse=True)
    if not done:
        return ""
    rows = "".join(f'<li class="bead">{_roadmap_bead(i, "closed", ready=False)}</li>' for i in done)
    return f'<details><summary>Closed ({len(done)})</summary><ul class="tree top">{rows}</ul></details>'


def _roadmap_card(issue: _RoadmapIssue, status: str, *, ready: bool) -> str:
    esc = html.escape
    chips = "".join(f'<span class="chip">{esc(c)}</span>' for c in issue.get("labels") or [])
    return (
        f'<div class="card s-{status}" {_roadmap_attrs(issue, status, ready=ready)}>'
        f'<span class="pri">P{esc(str(issue.get("priority", "?")))}</span><span class="id">{esc(issue["id"])}</span> '
        f"{esc(issue.get('title', ''))}{chips}</div>"
    )


def _roadmap_board(scope: list[_RoadmapIssue], by_id: dict[str, _RoadmapIssue]) -> str:
    columns: dict[str, list[str]] = {"Ready": [], "In progress": [], "Blocked": [], f"Closed (last {_BOARD_CLOSED})": []}
    names = list(columns)
    done = sorted((i for i in scope if i.get("status") == "closed"), key=lambda i: i.get("closed_at") or "", reverse=True)
    for issue in scope:
        status = _roadmap_status(issue, by_id)
        if status == "closed":
            continue
        column = {"open": 0, "in_progress": 1}.get(status, 2)
        card = _roadmap_card(issue, status, ready=column == 0)
        columns[names[column]].append(card)
    columns[names[3]] = [_roadmap_card(i, "closed", ready=False) for i in done[:_BOARD_CLOSED]]
    cols = "".join(f'<div class="col"><h3>{html.escape(n)} ({len(c)})</h3>{"".join(c)}</div>' for n, c in columns.items())
    return f'<div class="cols">{cols}</div>'


def _roadmap_section(issues: list[_RoadmapIssue], key: str, scope: list[_RoadmapIssue], *, selected: bool) -> str:
    by_id = _roadmap_index(issues)
    tally = dict.fromkeys(_STATUS_ORDER, 0)
    for issue in scope:
        tally[_roadmap_status(issue, by_id)] += 1
    counts = "".join(f'<span class="s-{s}">{tally[s]} {s}</span>' for s in _STATUS_ORDER)
    left = tally["open"] + tally["in_progress"] + tally["blocked"]
    done = tally["closed"]
    counts = (
        f'<div class="progress"><b>left: {left}</b> &middot; done: {done} '
        f'<progress value="{done}" max="{max(left + done, 1)}"></progress> {100 * done // max(left + done, 1)}%</div>' + counts
    )
    asks = [i for i in scope if _roadmap_wants_owner(i)]
    box = ""
    if asks:
        lines = "".join(
            f'<li><span class="id">{html.escape(i["id"])}</span>{html.escape(i.get("title", ""))}'
            f' <span class="hint">{html.escape(_roadmap_owner_hint(i))}</span></li>'
            for i in asks
        )
        box = f'<div class="owner"><h3>Needs the owner ({len(asks)})</h3><ul>{lines}</ul></div>'
    on = " on" if selected else ""
    return (
        f'<section class="epic{on}" data-epic="{html.escape(key)}"><div class="counts">{counts}</div>{box}'
        f'<div class="view view-tree"><h2>What opens up</h2>{_roadmap_tree(scope, by_id)}{_roadmap_closed(scope)}</div>'
        f'<div class="view view-board">{_roadmap_board(scope, by_id)}</div></section>'
    )


def _roadmap_open_count(issues: list[_RoadmapIssue], epic: _RoadmapIssue) -> int:
    return sum(1 for i in _roadmap_descendants(issues, epic["id"]) if i.get("status") != "closed")


def default_epic(issues: list[_RoadmapIssue]) -> str | None:
    epics = [i for i in issues if i.get("issue_type") == "epic"]
    if not epics:
        return None
    return max(epics, key=lambda e: _roadmap_open_count(issues, e))["id"]


def _roadmap_parts(issues: list[_RoadmapIssue], epic_id: str | None) -> tuple[str, str, str, str]:
    epics = [i for i in issues if i.get("issue_type") == "epic" and _roadmap_descendants(issues, i["id"])]
    ids = {e["id"] for e in epics}
    chosen = epic_id if epic_id in ids or epic_id == _ALL else (epics[0]["id"] if epics else _ALL)
    flat = [i for i in issues if i.get("issue_type") != "epic"]
    entries = [(e["id"], f"{e['id']} {e.get('title', '')} ({_roadmap_open_count(issues, e)} open)") for e in epics]
    entries.append((_ALL, f"all epics ({sum(1 for i in flat if i.get('status') != 'closed')} open)"))
    options = "".join(f'<option value="{html.escape(k)}"{" selected" if k == chosen else ""}>{html.escape(t)}</option>' for k, t in entries)
    sections = "".join(_roadmap_section(issues, e["id"], _roadmap_descendants(issues, e["id"]), selected=e["id"] == chosen) for e in epics)
    sections += _roadmap_section(issues, _ALL, flat, selected=chosen == _ALL)
    names = sorted({c for i in issues for c in i.get("labels") or []})
    labels = '<option value="">any label</option>' + "".join(f'<option value="{html.escape(n)}">{html.escape(n)}</option>' for n in names)
    return options, sections, chosen, labels


def render(issues: list[_RoadmapIssue], epic_id: str | None) -> str:
    options, sections, _, labels = _roadmap_parts(issues, epic_id)
    priorities = '<option value="">any priority</option>' + "".join(f'<option value="{n}">P{n}</option>' for n in range(5))
    statuses = '<option value="">any status</option>' + "".join(
        f'<option value="{v}">{v}</option>' for v in ("ready", "open", "in_progress", "blocked", "deferred", "closed")
    )
    css = (_ASSETS / "page.css").read_text(encoding="utf-8")
    js = (_ASSETS / "page.js").read_text(encoding="utf-8")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Tasks</title>'
        f"<style>{css}</style></head><body><header>"
        f'<label>Epic <select id="epic-pick">{options}</select></label>'
        '<button data-view="tree">Tree</button><button data-view="board">Board</button>'
        f'<select id="f-label">{labels}</select><select id="f-pri">{priorities}</select><select id="f-status">{statuses}</select>'
        '<input id="f-q" type="search" placeholder="search id or title"></header>'
        f"<main>{sections}</main><script>{js}</script></body></html>"
    )


def data_json(issues: list[_RoadmapIssue]) -> str:
    options, sections, chosen, labels = _roadmap_parts(issues, default_epic(issues))
    return json.dumps({"options": options, "sections": sections, "chosen": chosen, "labels": labels})


class Snapshot:
    """The backlog as `bd` reports it, re-read at most once per `ttl` seconds."""

    def __init__(self, runner: Callable[[], list[_RoadmapIssue]], clock: Callable[[], float], ttl: float) -> None:
        self._runner = runner
        self._clock = clock
        self._ttl = ttl
        self._at = -ttl - 1.0
        self._issues: list[_RoadmapIssue] = []

    def issues(self) -> list[_RoadmapIssue]:
        now = self._clock()
        if now - self._at >= self._ttl:
            self._issues = self._runner()
            self._at = now
        return self._issues


def respond(path: str, snapshot: Snapshot) -> tuple[int, str, bytes]:
    """Route one GET: (status, content type, body)."""
    if path == "/data":
        return 200, "application/json", data_json(snapshot.issues()).encode()
    if path == "/":
        issues = snapshot.issues()
        return 200, "text/html; charset=utf-8", render(issues, default_epic(issues)).encode()
    return 404, "text/plain", b"not found"


def bd_issues() -> list[_RoadmapIssue]:
    done = subprocess.run(["bd", "list", "--all", "--json", "--limit", "0"], capture_output=True, text=True, check=True, timeout=120)
    loaded: list[_RoadmapIssue] = json.loads(done.stdout)
    return loaded


def _roadmap_handler(snapshot: Snapshot) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            try:
                status, kind, body = respond(self.path.split("?")[0], snapshot)
            except (subprocess.SubprocessError, OSError, ValueError) as err:
                status, kind, body = 500, "text/plain", f"bd failed: {err}".encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the beads roadmap on 127.0.0.1 (needs `bd` on PATH); the page polls /data.")
    parser.add_argument(
        "--prefer", type=int, help="the port to try first (default: stable per worktree path); a taken one walks on to the next free port"
    )
    args = parser.parse_args(argv)
    snapshot = Snapshot(bd_issues, time.monotonic, ttl=2.0)
    handler = _roadmap_handler(snapshot)
    preferred = args.prefer if args.prefer is not None else listen.preferred_port(Path.cwd().resolve())
    server = listen.bind_walking(lambda port: ThreadingHTTPServer(("127.0.0.1", port), handler), preferred)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    URL_FILE.write_text(url, encoding="utf-8")
    # SIGTERM (what `tasks-stop` sends) raises SystemExit, so the finally below removes both files.
    signal.signal(signal.SIGTERM, lambda _signum, _frame: sys.exit(0))
    sys.stdout.write(f"tasks board: {url}\n")
    sys.stdout.flush()
    try:
        server.serve_forever()
    finally:
        PID_FILE.unlink(missing_ok=True)
        URL_FILE.unlink(missing_ok=True)
    return 0
