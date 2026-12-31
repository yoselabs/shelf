from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import pytest
from any_arch import Row, Rule, plant, rows

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_OWNERS = ("verb-cli",)
_RECIPE = "a standalone script a repo copies alone into its tools/: it cannot import verb-cli"
_ALLOWED = {
    **rows(
        _RECIPE,
        *(
            f"blueprint/src/blueprint/recipes/{name}.py"
            for name in ("check_coverage", "check_dockerfile_pins", "check_godot", "unity_integrity")
        ),
    ),
    **{
        key: Row(reason)
        for key, reason in {
            "blueprint/src/blueprint/cli_args.py": "the blueprint CLI's parser, split from __main__: stdlib only, no verb-cli",
            "blueprint/src/blueprint/docker_scaffold.py": "thin handler of cli_args.py's parsed docker verb; argparse annotation only",
            "blueprint/src/blueprint/image_cli.py": "thin handler of cli_args.py's parsed image verb; argparse annotation only",
            "blueprint/src/blueprint/image_updates.py": "thin handler of cli_args.py's parsed image-update verb; argparse annotation only",
            "blueprint/src/blueprint/secret_scan.py": "blueprint is stdlib only (bare clone, PYTHONPATH): no verb-cli",
            "blueprint/src/blueprint/compose_safety.py": "stdlib-only images gate entry point (`python -m`): no verb-cli",
            "blueprint/src/blueprint/compose_schema.py": "stdlib-only images gate entry point (`python -m`): no verb-cli",
            "blueprint/src/blueprint/dockerfile_safety.py": "stdlib-only images gate entry point (`python -m`): no verb-cli",
            "blueprint/src/blueprint/compose_pins.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/stdlib_shadow.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/dep_audit.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/workflow_pins.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/generated.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/node_test.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/node_audit.py": "blueprint is stdlib only (the gate runs it as `python -m`): no verb-cli",
            "blueprint/src/blueprint/unit_runner.py": "the runner gate-runner spawns: blueprint is stdlib only, no verb-cli",
            "stream-proc/src/stream_proc/_exec_gate.py": "a child-side gate script run by path: stdlib only, no shelf import",
            "tools/api_surface/api_surface.py": "a repo tool script, run by `uv run python`: stdlib only, no workspace import",
            "tools/catalog/catalog.py": "a repo tool script, run by `just`: stdlib only, no workspace import",
            "tools/version_watch/version_watch.py": "a repo tool script, run by `just`: one --json flag, argparse serves it",
            "tools/scan_rules/scan_rules.py": "a repo tool script, run by `just`: one root path flag, argparse serves it",
            "tools/stale_pins/stale_pins.py": "a repo tool script, run by `just`: two path flags, argparse serves it",
            "tools/fleet_report/fleet_report.py": "a repo tool script, run by `just`: repo paths and one --json flag, argparse serves it",
            "tools/preset_refresh/preset_refresh.py": "a repo tool script, run by `just`: takes no arguments, argparse only serves --help",
            "tools/corpus_diff/corpus_diff.py": "a repo tool script, run by hand before a release: stdlib only, no workspace import",
            "tools/consumer_smoke/consumer_smoke.py": "a repo tool script, run by hand before a release: stdlib only, no workspace import",
            "tools/release_blueprint/release_train.py": "a tool script run by `just release-blueprint`: argparse beside release_blueprint",
            "tools/release_blueprint/release_blueprint.py": (
                "release tool uses workspace blueprint.release_inventory with stdlib argparse, independent of verb-cli"
            ),
            "any-tasks/src/any_tasks/sync.py": "extracted task-sync parser: the existing four flags, stdlib only",
            "any-tasks/src/any_tasks/board/board.py": "extracted tasks board server: preserves the existing --prefer parser",
            "blueprint/src/blueprint/tasks_board/board.py": (
                "the tasks board server, run by the rendered `tasks` recipe: stdlib only, one --prefer flag"
            ),
            "tools/consumer_replay/consumer_replay.py": "a tool script run before a tag as bare `python3 -I`: stdlib only, path flags",
            "tools/tag_package/tag_package.py": "a tool script, run after a merge as bare `python3 -I`: stdlib only, argparse serves it",
            "tools/integrate/integrate.py": "a tool script, run by `just integrate` as bare `python3 -I`: stdlib only, no workspace import",
            "tools/worktrees/worktrees.py": "a tool script, run by `just worktrees` as bare `python3 -I`: stdlib only, a verb and flags",
            "tools/tag_check/tag_check.py": "a tool script, run by pre-push as bare `python3 -I`: stdlib only, no workspace import",
            "verbs/src/verbs/_cli.py": "a type annotation only (`parser`'s return type); the CLI is built on verb-cli",
            "gate-runner/src/gate_runner/cli.py": (
                "needs argparse.REMAINDER (`-- RUNNER`, `-- CMD`) and repeatable flags; verb-cli has neither"
            ),
            "gate-runner/src/gate_runner/capped.py": "the `capped` verb of gate-runner's cli.py, split out for size",
            "gate-runner/src/gate_runner/cli_history.py": "the `history` verb of gate-runner's cli.py, split out for size",
            "gate-runner/src/gate_runner/cli_steps.py": "the `steps` flags of gate-runner's cli.py, split out for size",
            "any-knowledge/src/any_knowledge/cli.py": "repeatable flags (--stack, --framework); verb-cli has none",
            "gate-runner-python/src/gate_runner_python/cli.py": (
                "the runner `gate-runner test` calls, beside gate-runner's CLI; same flag shapes"
            ),
        }.items()
    },
}


def _imports_argparse(source: Source) -> Iterator[Hit]:
    if source.package in _OWNERS or PurePosixPath(source.rel).name == "__main__.py":
        return
    for node in ast.walk(source.tree):
        if (isinstance(node, ast.Import) and any(a.name == "argparse" for a in node.names)) or (
            isinstance(node, ast.ImportFrom) and node.module == "argparse"
        ):
            yield source.rel, node.lineno


ARGPARSE = Rule(
    "argparse-home",
    "build the CLI on verb-cli, or list the file with a reason",
    _imports_argparse,
    _ALLOWED,
    scope=("{member}/src/**/*.py", "tools/**/*.py"),
)


@pytest.mark.parametrize(
    ("source", "path", "expected"),
    [
        ("import argparse", "packages/pkg/src/pkg/mod.py", True),
        ("from argparse import REMAINDER", "packages/pkg/src/pkg/mod.py", True),
        ("import os", "packages/pkg/src/pkg/mod.py", False),
        ("import argparse", "packages/verb-cli/src/verb_cli/mod.py", False),
        ("import argparse", "packages/pkg/src/pkg/__main__.py", False),
    ],
)
def test_the_scanner_sees_what_it_claims_to(tmp_path: Path, source: str, path: str, expected: bool) -> None:
    assert bool(plant(ARGPARSE, tmp_path, source, path)) is expected
