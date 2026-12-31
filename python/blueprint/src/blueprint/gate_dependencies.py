from __future__ import annotations

import difflib
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import agents_docs, findings, initial_setup, parts_folder, shelf_manifest_scan, shelf_snapshot, shelf_sources, upgrade_steps
from blueprint.concerns.mise import tool_pins
from blueprint.concerns.node import setup as node_setup
from blueprint.concerns.python import setup as python_setup
from blueprint.model import Context
from blueprint.model_walk import walk
from blueprint.profile import detect, load_state
from blueprint.release_inventory import Inventory
from blueprint.stack_manifests import python_stack_folder
from blueprint.tools import node_dependencies, pin_project, python_dependencies

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.model import Profile


def initial(repo: Path, profile: Profile) -> bool:
    return bool(python_dependencies.STACKS & set(profile.stacks) or node_setup.eligible(repo)) and fresh(repo)


def needed_tools(repo: Path, profile: Profile, env: Mapping[str, str]) -> dict[str, str]:
    needed = tool_pins.needed(Context(repo=repo, profile=profile, env=dict(env)))
    if initial(repo, profile):
        needed.update(dict.fromkeys(python_setup.INITIAL_TOOLS, "the initial gate"))
        if node_setup.eligible(repo):
            needed.update(node_setup.initial_tools())
    return needed


def fresh(repo: Path) -> bool:
    if any((repo / folder).is_dir() for folder in (parts_folder.FOLDER, parts_folder.LEGACY)):
        return False
    if (repo / findings.RECORD).is_file() or load_state(repo).waivers:
        return False
    own_pin = pin_project.text(shelf_sources.canonical_url(), shelf_sources.snapshot_tag())
    for path in walk(repo, python_dependencies.PROJECT):
        text = path.read_text()
        if text == own_pin and pin_project.owns(repo, path.parent.relative_to(repo).as_posix()):
            continue
        data = tomllib.loads(text)
        if python_dependencies.adopted(data, shelf_manifest_scan.requirement_values(data)):
            return False
    return True


def environment(repo: Path, env: Mapping[str, str], *, first_setup: bool) -> Mapping[str, str]:
    return initial_setup.environment(repo, env) if first_setup else env


def install_tools(repo: Path, env: Mapping[str, str]) -> None:
    upgrade_steps.run_process(
        ("mise", "install", "--locked"),
        cwd=repo,
        env={**env, "MISE_IGNORED_CONFIG_PATHS": env["HOME"] + "/.config/mise", "MISE_SYSTEM_CONFIG_FILE": "/nonexistent/mise/config.toml"},
    )


def planned(repo: Path) -> dict[str, str]:
    if not fresh(repo):
        return {}
    profile = detect(repo, load_state(repo))
    if not set(profile.stacks) & python_dependencies.SUPPORTED:
        return {}
    folders = {folder for stack, folder in profile.stack_folders if stack in python_dependencies.STACKS}
    fallback = pin_project.existing(repo) or (pin_project.FOLDER if pin_project.plan(repo, profile.stacks) else python_stack_folder(repo))
    wanted = python_dependencies.requirements(shelf_snapshot.packaged_versions())
    changes = {
        **python_dependencies.repo_plan(repo, folders, fallback, wanted, _shelf_sources()),
        **node_dependencies.repo_plan(repo, profile.stacks, profile.stack_folders),
    }
    return python_setup.files(repo, changes) if set(profile.stacks) & python_dependencies.STACKS else changes | starter_files(repo)


def starter_files(repo: Path) -> dict[str, str]:
    return node_setup.files(repo) if fresh(repo) else {}


def _shelf_sources() -> dict[str, dict[str, str]]:
    inventory = Inventory.from_json(shelf_snapshot.INVENTORY.read_text())
    packages = {package.name: package.dependencies for package in inventory.packages}
    return {
        name: {
            "git": shelf_sources.canonical_url(),
            "subdirectory": shelf_snapshot.subdirectory(name),
            "tag": shelf_sources.snapshot_tag(),
        }
        for name in python_dependencies.shelf_packages(packages)
    }


def diffs(repo: Path) -> dict[str, str]:
    changes = planned(repo)
    found = {
        name: "\n".join(
            difflib.unified_diff(
                (path.read_text() if (path := repo / name).is_file() else "").splitlines(),
                after.splitlines(),
                f"a/{name}",
                f"b/{name}",
                lineterm="",
            )
        )
        for name, after in changes.items()
    }
    for argv, folder in _commands(repo, changes):
        name = next(iter(changes))
        found[name] += f"\nthen run in {folder.relative_to(repo).as_posix()}: {' '.join(argv)}"
    return found


def _commands(repo: Path, changes: Mapping[str, str]) -> list[tuple[tuple[str, ...], Path]]:
    manifests = tuple(name for name in changes if name.endswith(python_dependencies.PROJECT))
    owners = upgrade_steps.lock_owners(repo, manifests)
    return [*python_dependencies.commands(repo, owners), *node_dependencies.commands(repo, changes)]


def steps(repo: Path) -> list[str]:
    return [python_setup.step(name) for name in diffs(repo)]


def write(repo: Path, env: Mapping[str, str], *, commands: bool) -> list[str]:
    return write_files(repo, env, planned(repo), commands=commands)


def write_files(repo: Path, env: Mapping[str, str], changes: Mapping[str, str], *, commands: bool) -> list[str]:
    for name in changes:
        agents_docs.require_writable(repo, name)
    for name, text in changes.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    if commands:
        for argv, folder in _commands(repo, changes):
            asked = (
                {
                    **env,
                    "MISE_IGNORED_CONFIG_PATHS": str(Path(env["HOME"]) / ".config" / "mise"),
                    "MISE_SYSTEM_CONFIG_FILE": "/nonexistent/mise/config.toml",
                }
                if argv[0] == "mise"
                else env
            )
            upgrade_steps.run_process(argv, cwd=folder, env=asked)
    return list(changes)
