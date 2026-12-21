"""Vite as a framework on the node stack: found by its config file, judged by the rows ogy's ui/ already satisfies."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_NOT_PASSING = {Verdict.FAILING, Verdict.NOT_SET_UP}
_FRESHNESS = 'check:\n\tpnpm exec vite build --outDir "$BUILT" --emptyOutDir\n\tdiff -r "$BUILT" static\n'


def _rows(repo: Repo) -> dict[str, tuple[Verdict, str]]:
    rows = run(repo.root, concern="framework", env=repo.env).rows
    return {r.id: (r.verdict, r.evidence) for r in rows if r.id.startswith("framework.vite.")}


def _vite(repo: Repo, config: str = "vite.config.ts") -> None:
    repo.write(f"ui/{config}", 'export default { build: { outDir: "../static", emptyOutDir: true } };\n')


def test_a_vite_config_in_a_subfolder_is_found_with_its_folder(repo: Repo) -> None:
    _vite(repo)
    assert "in ui" in _rows(repo)["framework.vite.profile"][1]


def test_every_vite_config_extension_marks_the_framework(repo: Repo) -> None:
    for config in ("vite.config.js", "vite.config.mts", "vite.config.mjs"):
        fresh = repo
        _vite(fresh, config)
        assert "framework.vite.profile" in _rows(fresh)
        (fresh.root / "ui" / config).unlink()


def test_no_vite_config_means_no_vite_rows(repo: Repo) -> None:
    repo.write("ui/package.json", '{"devDependencies":{"vitest":"1"}}')
    assert _rows(repo) == {}


def test_the_build_row_wants_vite_build_in_the_gate(repo: Repo) -> None:
    _vite(repo)
    repo.write("justfile", "check:\n\tpnpm exec vite build\n")
    assert _rows(repo)["framework.vite.build"][0] is Verdict.PASSING
    repo.write("justfile", "check:\n\ttrue\n")
    assert _rows(repo)["framework.vite.build"][0] in _NOT_PASSING


def test_the_freshness_row_passes_when_the_gate_rebuilds_into_a_temp_dir_and_fails_when_it_never_does(repo: Repo) -> None:
    _vite(repo)
    repo.write("justfile", _FRESHNESS)
    assert _rows(repo)["framework.vite.surface-integrity"][0] is Verdict.PASSING
    repo.write("justfile", "check:\n\tpnpm exec vite build\n")  # a smoke build alone does not see a stale committed folder
    assert _rows(repo)["framework.vite.surface-integrity"][0] in _NOT_PASSING


def test_a_vite_config_with_no_outdir_builds_to_the_default_folder_and_the_row_still_judges_the_gate(repo: Repo) -> None:
    """a2kay's frontend/vite.config.ts sets no `outDir`: the build goes to Vite's default `dist`, which the row accepts."""
    repo.write("frontend/vite.config.ts", "import { defineConfig } from 'vite';\nexport default defineConfig({ server: {} });\n")
    repo.write("justfile", _FRESHNESS)
    assert _rows(repo)["framework.vite.surface-integrity"][0] is Verdict.PASSING
    repo.write("justfile", "check:\n\tpnpm exec vite build\n")
    assert _rows(repo)["framework.vite.surface-integrity"][0] in _NOT_PASSING


def test_the_hygiene_row_wants_engine_strict_in_the_folders_npmrc(repo: Repo) -> None:
    _vite(repo)
    assert _rows(repo)["framework.vite.project-hygiene"][0] in _NOT_PASSING
    repo.write("ui/.npmrc", "engine-strict=true\n")
    assert _rows(repo)["framework.vite.project-hygiene"][0] is Verdict.PASSING


def test_no_vite_row_is_left_without_a_standard(repo: Repo) -> None:
    _vite(repo)
    assert [row for row, (verdict, _) in _rows(repo).items() if verdict is Verdict.NOT_CHECKED] == []


def test_the_version_row_wants_vite_declared_and_the_lockfile_committed(repo: Repo) -> None:
    _vite(repo)
    assert _rows(repo)["framework.vite.framework-version"][0] in _NOT_PASSING
    repo.write("ui/package.json", '{"devDependencies":{"vite":"8.4.0"}}')
    assert _rows(repo)["framework.vite.framework-version"][0] in _NOT_PASSING
    repo.write("ui/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    assert _rows(repo)["framework.vite.framework-version"][0] is Verdict.PASSING


def test_the_tests_row_wants_a_vitest_config_and_a_gate_that_runs_it(repo: Repo) -> None:
    _vite(repo)
    repo.write("ui/package.json", '{"devDependencies":{"vitest":"1"}}')
    repo.write("justfile", "check:\n\ttrue\n")
    assert _rows(repo)["framework.vite.tests"][0] in _NOT_PASSING
    repo.write("ui/vitest.config.ts", "export default {};\n")
    assert _rows(repo)["framework.vite.tests"][0] in _NOT_PASSING
    repo.write("justfile", "check:\n\tpnpm exec vitest run\n")
    assert _rows(repo)["framework.vite.tests"][0] is Verdict.PASSING


def test_a_hand_written_runner_with_no_vitest_still_fails_the_vite_tests_row(repo: Repo) -> None:
    _vite(repo)
    repo.write("ui/package.json", '{"scripts":{"test":"node --test"}}')
    repo.write("justfile", "check:\n\tpnpm test\n")
    assert _rows(repo)["framework.vite.tests"][0] in _NOT_PASSING


def test_no_test_runner_at_all_fails_one_row_not_two(repo: Repo) -> None:
    """D3: the node profile's tests row names a missing runner; the vite row does not name it a second time."""
    _vite(repo)
    repo.write("ui/package.json", '{"devDependencies":{"vite":"8"}}')
    repo.write("justfile", "check:\n\ttrue\n")
    stack = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    verdict, evidence = _rows(repo)["framework.vite.tests"]
    assert stack["stack.node.tests"] in _NOT_PASSING
    assert verdict is Verdict.NOT_APPLICABLE
    assert "stack.node.tests" in evidence


def test_the_roles_the_node_profile_owns_are_not_applicable_here(repo: Repo) -> None:
    _vite(repo)
    rows = _rows(repo)
    owned = ("binary-assets", "architecture", "hooks")
    assert {role: rows[f"framework.vite.{role}"][0] for role in owned} == dict.fromkeys(owned, Verdict.NOT_APPLICABLE)
