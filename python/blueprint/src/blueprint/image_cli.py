from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import approvals, config, exception_records, floor_pins, image_delivery, image_placement, owner_yes, render
from blueprint.errors import BlueprintError
from blueprint.image_entry import ImageEntry
from blueprint.toml_spans import headers, lex

if TYPE_CHECKING:
    import argparse
    from collections.abc import Mapping
    from pathlib import Path


def _without_image(text: str) -> str:
    tokens = lex(text)
    blocks = headers(tokens)
    for index, (at, path, array) in enumerate(blocks):
        if path == ("image",) and not array:
            end = tokens[blocks[index + 1][0]].start if index + 1 < len(blocks) else len(text)
            return text[: tokens[at].start] + text[end:]
    return text


def _prepare_delivery(repo: Path, env: Mapping[str, str]) -> None:
    render.preflight(repo)
    pinned = floor_pins.write_workflows(repo, env)
    if pinned.error:
        raise ValueError(pinned.error)


def _record(repo: Path, args: argparse.Namespace, env: Mapping[str, str]) -> str:
    context = args.context or image_placement.context(repo, args.dockerfile)
    entry = ImageEntry(
        args.image,
        args.dockerfile,
        context,
        args.compose,
        args.said,
        approvals.local_today(),
        "owner",
        homelab_stack=args.homelab_stack,
        homelab_said=args.homelab_said,
    )
    image_delivery.validate(repo, entry)
    data: dict[str, object] = {
        "image": entry.image,
        "dockerfile": entry.dockerfile,
        "context": entry.context,
        "compose": entry.compose,
        "said": entry.said,
        "confirmed_on": entry.confirmed_on,
        "decided_by": "owner",
    }
    if entry.homelab_stack:
        data.update({"homelab-stack": entry.homelab_stack, "homelab-said": entry.homelab_said})
    state, _, source = config.state(repo)
    path = repo / image_delivery.WORKFLOW
    if state.image.image:
        image_delivery.require_writable(repo)
    elif path.exists():
        message = f"hand-written {image_delivery.WORKFLOW}: kept; reconcile it and remove it before opting in"
        raise ValueError(message)
    else:
        render.preflight(repo)
    source = source or config.STATE_FILE
    target = repo / source
    if target.is_symlink() or not target.resolve().is_relative_to(repo.resolve()):
        message = f"image adoption state must stay inside the repository: {source}"
        raise ValueError(message)
    before = target.read_text() if target.exists() else ""
    after = _without_image(before).rstrip() + "\n\n[image]\n" + "".join(f"{k} = {exception_records.literal(v)}\n" for k, v in data.items())
    data["approved_claim"] = owner_yes.confirmation_token([after], data, "image")
    after += f"approved_claim = {json.dumps(data['approved_claim'])}\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(after)
    try:
        _prepare_delivery(repo, env)
    except (OSError, ValueError, ModuleNotFoundError):
        if before:
            target.write_text(before)
        else:
            target.unlink()
        raise
    return source


def command(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    repo = args.repo.expanduser().resolve()
    try:
        source = _record(repo, args, env)
        written = render.write(repo)
    except (ValueError, OSError, ModuleNotFoundError, subprocess.SubprocessError, BlueprintError) as exc:
        sys.stderr.write(f"blueprint image: {exc}\n")
        return 2
    sys.stdout.write(f"image delivery: recorded yes in {source}\n" + "".join(f"wrote {name}\n" for name in written))
    return 0
