from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import logging
import os
import subprocess
import tomllib
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, assert_never

import stream_proc

from blueprint import facts, parts_folder, tally
from blueprint.model import FixedBy, Verdict, without_git_location
from blueprint.runner import active

if TYPE_CHECKING:
    from blueprint.tally import Row, Run


def mark(row: Row) -> str:
    match row.verdict:
        case Verdict.PASSING:
            return "✅"
        case Verdict.NOT_CHECKED:
            return "🔒"
        case Verdict.NOT_APPLICABLE:
            return "-"
        case Verdict.FAILING | Verdict.NOT_SET_UP:
            return "⚠️" if row.fixed_by is FixedBy.OWNER else "❌"
        case _:
            assert_never(row.verdict)


def _yn(value: object) -> str:
    return "-" if value is None else ("yes" if value else "no")


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    return (head[:space] if space > limit // 2 else head).rstrip(" ,;:") + "…"


def fingerprint(row: Row) -> str:
    return hashlib.sha256(f"{row.key}={row.verdict}".encode()).hexdigest()[:12]


def _rows_fingerprint(rows: list[Row] | tuple[Row, ...]) -> str:
    return hashlib.sha256("\n".join(sorted(fingerprint(r) for r in rows)).encode()).hexdigest()[:12]


_FP_OPENING = "verdicts: "


def _unchanged(path: Path, fp: str) -> bool:
    try:
        return f"\n{_FP_OPENING}{fp}\n" in path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    except (OSError, UnicodeError) as exc:
        logging.getLogger(__name__).warning("%s: previous report unreadable; rewriting: %s", path, exc)
        return False


@dataclasses.dataclass(frozen=True)
class Batch:
    agent: tuple[Row, ...]
    owner: tuple[Row, ...]
    commit_message: str


def converge_batch(rows: list[Row] | tuple[Row, ...]) -> Batch:
    bad = sorted((r for r in rows if r.verdict.is_bad), key=lambda r: (r.concern, r.id))
    agent = tuple(r for r in bad if r.fixed_by is not FixedBy.OWNER)
    owner = tuple(r for r in bad if r.fixed_by is FixedBy.OWNER)
    return Batch(agent, owner, f"blueprint converge: {', '.join(r.id for r in agent)}" if agent else "blueprint converge: nothing to fix")


def table(rows: list[Row] | tuple[Row, ...]) -> str:
    lines = ["| | checkpoint | set up | working | evidence | remediation | fixed by |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        gap = " (blueprint gap)" if r.blueprint_gap else ""
        by = r.fixed_by if r.remediation else "-"
        lines.append(
            f"| {mark(r)} | `{r.id}`{gap} | {_yn(r.set_up)} | {_yn(r.working)} | "
            f"{_cell(r.evidence)} | {_cell(r.remediation) or '-'} | {by} |"
        )
    return "\n".join(lines)


@functools.cache
def engine() -> str:
    here = Path(__file__).resolve().parent
    commit = ""
    try:
        done = stream_proc.completed(
            ["git", "-C", str(here), "rev-parse", "--short=9", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=without_git_location(os.environ),
        )
        commit = done.stdout.strip() if done.returncode == 0 else ""
        if done.returncode:
            logging.getLogger(__name__).warning("%s: engine commit unavailable (%s): %s", here, done.returncode, done.stderr.strip())
    except (OSError, subprocess.TimeoutExpired) as exc:
        logging.getLogger(__name__).warning("%s: engine commit unavailable: %s", here, exc)
        commit = ""
    manifest = here.parents[1] / "pyproject.toml"
    try:
        version = str(tomllib.loads(manifest.read_text())["project"]["version"])
    except FileNotFoundError:
        version = ""
    except (OSError, UnicodeError, KeyError, tomllib.TOMLDecodeError) as exc:
        logging.getLogger(__name__).warning("%s: engine version unavailable: %s", manifest, exc)
        version = ""
    parts = [f"shelf `{commit}`" if commit else "", f"blueprint {version}" if version else ""]
    return " · ".join(x for x in parts if x) or "unknown"


def _scope(run: Run) -> str:
    checked = list(dict.fromkeys(r.concern.split("/")[0] for r in run.rows))
    missing = [c for c in dict.fromkeys(c.concern for c in active(run.profile)) if c not in checked]
    audit = f"audit-only checkpoints not run ({run.skipped_audit})" if run.skipped_audit else "audit-only checkpoints included"
    return f"concerns checked: {', '.join(checked) or 'none'} · not run: {', '.join(missing) or 'none'} · {audit}"


def _header(run: Run) -> str:
    p = run.profile
    files = dict(p.stack_files)
    stacks = ", ".join(f"{s} (from {files[s]})" if s in files else s for s in p.stacks) or "none detected"
    return (
        f"kind: {p.kind} · stacks: {stacks} · surfaces: {', '.join(p.surfaces) or '-'} · "
        f"traits: {', '.join(p.traits) or '-'} · tracker: {p.tracker or 'none'} · checkpoint set: `{run.set_hash}`\n\n"
        f"engine: {engine()}\n\n{_scope(run)}"
    )


def overrides_section(run: Run, today: date | None = None) -> str:
    day = today or date.today()  # noqa: DTZ011
    lines = ["## Overrides", ""]
    if not run.overrides:
        lines.append("none")
    for o in run.overrides:
        scope = f" scope `{o.scope}`" if o.scope else " (whole checkpoint)"
        status = o.problem(day)
        lines.append(
            f"- `{o.id}`{scope}: {o.reason.strip() or 'no reason'} · decided by {o.decided_by} · {o.lasts}"
            + (f" · not counted: {status}" if status else "")
        )
    for notice in run.notices:
        head, _, command = notice.partition("\n")
        lines += ["", f"⚠️ {head}"]
        if command:
            lines += ["", "```sh", command, "```"]
    return "\n".join(lines)


LAYER_TITLES = {"generic": "Generic: any repo", "stack": "Stack-specific", "framework": "Framework-specific", "agent": "Agent harness"}


def _concerns(run: Run) -> list[tuple[str, str]]:
    seen = dict.fromkeys((r.layer, r.concern) for r in run.rows)
    return sorted(seen, key=lambda lc: list(LAYER_TITLES).index(lc[0]) if lc[0] in LAYER_TITLES else len(LAYER_TITLES))


def summary(run: Run) -> str:
    lines = ["| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |", "|---|---|---|---|---|---|---|"]
    last_layer = ""
    for layer, concern in _concerns(run):
        rows = [r for r in run.rows if r.concern == concern]
        count = {m: sum(mark(r) == m for r in rows) for m in ("✅", "❌", "⚠️", "🔒")}
        first = next((r for r in rows if mark(r) in {"❌", "⚠️"}), None)
        gaps = sum(r.blueprint_gap for r in rows)
        note = f"`{first.id}`: {clip(_cell(first.evidence), 90)}" if first else ("blueprint gap" if gaps else "-")
        title = LAYER_TITLES.get(layer, layer) if layer != last_layer else ""
        last_layer = layer
        lines.append(f"| {title} | {concern} | {count['✅']} | {count['❌']} | {count['⚠️']} | {count['🔒']} | {note} |")
    if run.skipped_audit:
        lines += ["", f"audit-only checkpoints not run: {run.skipped_audit}; these counts omit them, add `--audit`."]
    return "\n".join(lines)


def markdown(run: Run) -> str:
    out = [
        _header(run),
        "",
        overrides_section(run),
        "",
        "## Facts and evidence",
        "",
        *facts.lines(run.profile.facts, run.profile.evidence, run.profile.classified, run.profile.rejected),
        "",
    ]
    out += [f"⚠️ {p}" for p in run.problems]
    out += [summary(run), ""]
    last_layer = ""
    for layer, concern in _concerns(run):
        if layer != last_layer:
            out += [f"# {LAYER_TITLES.get(layer, layer)}", ""]
            last_layer = layer
        out += [f"## {concern}", "", table([r for r in run.rows if r.concern == concern]), ""]
    return "\n".join(out)


_BRIEF_EVIDENCE = 200
_BRIEF_FIX = 240


def gate(run: Run) -> str:
    lines = [f"blueprint: {p}" for p in run.problems]
    lines += [f"blueprint: warning: {n}" for n in run.notices]
    lines += [
        f"blueprint: {mark(r)} {r.id} -- {r.verdict}"
        f": {clip(r.evidence, _BRIEF_EVIDENCE)}" + (f" -> {clip(r.remediation, _BRIEF_FIX)}" if r.remediation else "")
        for r in run.rows
        if not r.verdict.is_quiet
    ]
    cut = any(len(r.evidence) > _BRIEF_EVIDENCE or len(r.remediation) > _BRIEF_FIX for r in run.rows if not r.verdict.is_quiet)
    lines.append(f"blueprint: {tally.line(run)} (set {run.set_hash})" + (" · cut text: bare `blueprint`" if cut else ""))
    return "\n".join(lines)


def as_json(run: Run) -> str:
    p = run.profile
    return json.dumps(
        {
            "profile": {"kind": p.kind, "surfaces": p.surfaces, "traits": p.traits, "stacks": p.stacks, "tracker": p.tracker},
            "overrides": [o.as_dict() for o in run.overrides],
            "notices": run.notices,
            "facts_and_evidence": facts.as_dict(p.facts, p.evidence, p.classified, p.rejected),
            "set_hash": run.set_hash,
            "problems": run.problems,
            "rows": [
                {
                    "id": r.id,
                    "concern": r.concern,
                    "statement": r.statement,
                    "verdict": str(r.verdict),
                    "set_up": r.set_up,
                    "working": r.working,
                    "evidence": r.evidence,
                    "remediation": r.remediation,
                    "fixed_by": str(r.fixed_by),
                    "blueprint_gap": r.blueprint_gap,
                    "layer": r.layer,
                    **({"project": r.project} if r.project else {}),
                }
                for r in run.rows
            ],
        },
        indent=2,
        ensure_ascii=False,
    )


REPORTS_DIR = parts_folder.REPORTS
_STAMP_OPENING = "Written by `blueprint check --write` on "


def write(run: Run, repo: Path, today: date) -> list[Path]:
    return _write(run, repo, today, prune=True)


def write_concern(run: Run, repo: Path, today: date) -> list[Path]:
    return _write(run, repo, today, prune=False)


def _write(run: Run, repo: Path, today: date, *, prune: bool) -> list[Path]:
    out_dir = repo / REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".gitignore").write_text("*\n", encoding="utf-8")
    stamp = f"{_STAMP_OPENING}{today.isoformat()}; rewritten only when a checkpoint verdict changes."
    written: list[Path] = []

    def emit(path: Path, rows: list[Row] | tuple[Row, ...], body: str) -> None:
        fp = _rows_fingerprint(rows)
        if not _unchanged(path, fp):
            path.write_text(body.replace("{stamp}", f"{stamp}\n\n{_FP_OPENING}{fp}", 1), encoding="utf-8")
        written.append(path)

    head = f"{_header(run)}\n\n{overrides_section(run, today)}"
    emit(out_dir / "README.md", run.rows, f"# Blueprint\n\n{{stamp}}\n\n{head}\n\n{summary(run)}\n")
    for layer, concern in _concerns(run):
        rows = [r for r in run.rows if r.concern == concern]
        path = out_dir / f"{concern.replace('/', '-')}.md"
        title = f"# Blueprint: {concern} ({LAYER_TITLES.get(layer, layer)})"
        emit(path, rows, f"{title}\n\n{{stamp}}\n\n{head}\n\n{table(rows)}\n")
    if prune:
        kept = set(written)
        for stale in sorted(p for p in out_dir.glob("*.md") if p not in kept):
            text = stale.read_text(encoding="utf-8", errors="replace")  # lossy-ok: detect
            if text.startswith("# Blueprint: ") and _STAMP_OPENING in text:
                stale.unlink()
    return written
