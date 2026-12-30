from __future__ import annotations

import configparser
import sys
from datetime import timedelta
from typing import TYPE_CHECKING

from blueprint import approvals, config, exception_import, exception_records, owner_yes
from blueprint.exemption import Shape, day
from blueprint.model_registry import SEALED
from blueprint.profile import justification_problem
from blueprint.runner import known_ids
from blueprint.tools import importlinter, setting_ignores
from blueprint.waivers import MAX_DAYS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date
    from pathlib import Path

    from blueprint.cli_args import Arguments
    from blueprint.exception_records import Record


def _exception_day(value: str | None, today: date) -> date | None:
    if value is None:
        return None
    parsed = day(value)
    if parsed is None or parsed < today:
        message = f"expected a date on or after {today}, YYYY-MM-DD: {value!r}"
        raise ValueError(message)
    return parsed


def _pending_exception(args: Arguments, today: date) -> dict[str, object]:
    if not args.reason.strip() or not args.subject.strip():
        message = "an exception needs a non-empty subject and reason"
        raise ValueError(message)
    if args.kind in {"override", "waiver"} and args.subject in SEALED:
        message = f"{args.subject} is sealed: an override or waiver cannot excuse it"
        raise ValueError(message)
    factories = {
        "override": _pending_override,
        "waiver": _pending_waiver,
        "allow": _pending_allow,
        "approval": _pending_approval,
    }
    data = {**factories[args.kind](args, today), "reason": args.reason, "decided_by": "agent"}
    if args.kind in {"override", "waiver"} and args.project:
        data["project"] = args.project
    return data


def _pending_override(args: Arguments, today: date) -> dict[str, object]:
    expires = _exception_day(args.expires, today)
    if args.subject == "image.vulnerability" and (expires is None or not args.scope.strip()):
        message = "an image vulnerability exception needs --scope <vulnerability-id> and --expires YYYY-MM-DD"
        raise ValueError(message)
    adr = (args.adr or "").strip()
    problem = justification_problem("override", args.reason, expires, adr)
    if problem or (args.subject == "detection" and not args.scope.strip()):
        raise ValueError(problem or "a detection override needs --scope")
    data: dict[str, object] = {"id": args.subject}
    data.update({"expires": expires} if expires else {"adr": adr})
    if args.scope:
        data["scope"] = args.scope
    return data


def _pending_waiver(args: Arguments, today: date) -> dict[str, object]:
    if args.subject not in known_ids():
        message = f"waiver {args.subject!r} is not a checkpoint of this blueprint version; use blueprint --list"
        raise ValueError(message)
    since = day(args.since) if args.since else today
    until = _exception_day(args.until, today)
    if since is None or since > today or until is None or until > since + timedelta(days=MAX_DAYS):
        message = f"a waiver needs --since no later than today and --until within {MAX_DAYS} days of since"
        raise ValueError(message)
    return {"id": args.subject, "since": since, "until": until}


def _pending_allow(args: Arguments, today: date) -> dict[str, object]:
    until = _exception_day(args.until, today)
    return {"until": until} if until else {}


def _pending_approval(args: Arguments, today: date) -> dict[str, object]:
    rule = args.subject
    if rule.startswith(exception_import.PREFIX):
        rule = setting_ignores.rule(importlinter.IGNORE_SETTING, exception_import.import_edge(rule))
    data = {"rule": rule, "file": args.file, "count": args.count, "reason": args.reason, "decided_by": "agent"}
    problem = approvals.Approval(Shape.APPROVAL.parse(data), args.count).problem(today)
    if problem and problem != 'decided_by is not "owner"':
        raise ValueError(problem)
    if args.count < 1 or args.file.startswith("/") or ".." in args.file.split("/"):
        message = "an approval needs a positive --count and one file inside the repo"
        raise ValueError(message)
    if args.contract and not args.subject.startswith(exception_import.PREFIX):
        message = f"--contract is only for a {importlinter.IGNORE_SETTING} approval"
        raise ValueError(message)
    if until := _exception_day(args.until, today):
        data["until"] = until
    return data


def _exception_listing(repo: Path, docs: Mapping[str, str], today: date) -> str:
    rejected = owner_yes.in_tree(repo)
    lines = []
    for record in exception_records.records(docs):
        shape = Shape(record.kind)
        parsed = shape.parse(record.data)
        unsigned = parsed.lacks_yes(today)
        unheld = True
        if not unsigned:
            token = owner_yes.confirmation_token(docs.values(), record.data, record.where)
            unheld = any(f"yes-id {token}" in line for line in rejected)
        state = "accepted"
        if unsigned or unheld:
            state = "changed since the owner's yes" if record.approved_claim else "waiting for the owner"
        expiry = record.data.get("expires", record.data.get("until", "no expiry"))
        lines.append(f"{record.id} | {record.kind} {record.subject} | {record.data.get('reason', '')} | {expiry} | {state}")
    return "\n".join(lines) if lines else "No exceptions."


def _exception_question(record: Record) -> str:
    data = record.data
    expiry = data.get("expires", data.get("until"))
    duration = "without an expiry"
    if expiry:
        duration = f"until {expiry}"
    elif data.get("adr"):
        duration = f"under decision {data['adr']}"
    requests = {
        "override": f"leave {record.subject} failing",
        "waiver": f"postpone fixing {record.subject}",
        "allow": f"keep {record.subject} outside the lint and type checks",
        "approval": f"allow {data.get('count', 1)} occurrence(s) of {record.subject}",
    }
    return f"Ask the owner in chat: May we {requests[record.kind]} {duration}, because {data['reason']}?"


def prepare_add(repo: Path, args: Arguments, docs: dict[str, str], today: date) -> tuple[dict[str, str], str]:
    data = _pending_exception(args, today)
    if args.kind == "approval" and (repo / args.file).is_dir():
        message = "an approval names one file, not a directory"
        raise ValueError(message)
    after = dict(docs)
    if args.kind == "approval" and args.subject.startswith(exception_import.PREFIX):
        before_tool, after_tool = exception_import.prepare(repo, args.file, args.contract, args.subject)
        docs[args.file] = before_tool
        after[args.file] = after_tool
    file, path = exception_records.destination(repo, docs, args.kind)
    if args.kind == "allow":
        path = (*path, args.subject)
    before_ids = {record.id for record in exception_records.records(docs)}
    after[file] = exception_records.append_record(after.get(file, ""), path, data)
    record = next(r for r in exception_records.records(after) if r.id not in before_ids)
    question = _exception_question(record)
    return after, f"{record.id}: waiting for the owner\n{question}\nAsk one question per exception; record only what they actually said."


def _change_exceptions(args: Arguments, docs: Mapping[str, str], today: date) -> dict[str, str]:
    all_records = exception_records.records(docs)
    selected: list[Record] = []
    for identifier in dict.fromkeys(args.ids):
        matches = [r for r in all_records if r.id == identifier]
        if len(matches) != 1:
            message = f"exception id {identifier!r} is missing or ambiguous; run blueprint exception list"
            raise ValueError(message)
        selected.append(matches[0])
    edits: dict[str, list[tuple[int, int, str]]] = {}
    if args.exception_verb == "yes" and not args.said.strip():
        message = "--said must quote the owner's actual, non-empty words in chat"
        raise ValueError(message)
    for record in selected:
        text = docs[record.file]
        changes = (
            record.remove(text)
            if args.exception_verb == "no"
            else record.stamp(text, {"decided_by": "owner", "confirmed_on": today, "said": args.said})
        )
        edits.setdefault(record.file, []).extend(changes)
    after = {name: exception_records.patch_text(text, edits.get(name, [])) for name, text in docs.items()}
    if args.exception_verb == "yes":
        edits = {}
        ids = set(args.ids)
        for record in exception_records.records(after):
            if record.id in ids:
                token = owner_yes.confirmation_token(after.values(), record.data, record.where)
                edits.setdefault(record.file, []).extend(record.stamp(after[record.file], {"approved_claim": token}))
        after = {name: exception_records.patch_text(text, edits.get(name, [])) for name, text in after.items()}
    return after


def _exception_action(args: Arguments, today: date) -> str:
    repo = args.repo.expanduser().resolve()
    docs = exception_records.documents(repo)
    if args.exception_verb == "list":
        return _exception_listing(repo, docs, today)
    if args.exception_verb == "add":
        config.validate_state_move(repo)
        after, output = prepare_add(repo, args, docs, today)
    else:
        after = _change_exceptions(args, docs, today)
        output = f"{args.exception_verb}: {', '.join(args.ids)}"
    exception_records.save(repo, docs, after)
    return output


def execute(args: Arguments, today: date) -> int:
    try:
        output = _exception_action(args, today)
    except (ValueError, OSError, configparser.Error) as exc:
        sys.stderr.write(f"blueprint exception: {exc}\n")
        return 2
    sys.stdout.write(output + "\n")
    return 0


def command(args: Arguments) -> int:
    return execute(args, approvals.local_today())
