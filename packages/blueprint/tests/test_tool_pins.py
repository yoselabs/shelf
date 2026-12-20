"""Tool pins: every tool the repo runs is pinned exactly in mise.toml, locked, and installed at that version (ADR 0024)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.model import FixedBy, Verdict
from blueprint.runner import Row, run, run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

_LOCK = """lockfile_version = 3

[[tools.prek]]
version = "0.5.5"

[[tools."github:gastownhall/beads"]]
version = "1.3.1"

[[tools.just]]
version = "1.58.0"
"""
_PINS = '[tools]\nprek = "0.5.5"\njust = "1.58.0"\n"github:gastownhall/beads" = { version = "1.3.1", bin = "bd" }\n'
_JUSTFILE = "check:\n    true\n\ntools:\n    mise install --locked\n"


def _rows(repo: Repo, *, audit: bool = False) -> dict[str, tuple[Verdict, str]]:
    report = (run_audit if audit else run)(repo.root, concern="stack", env=repo.env)
    ids = {"stack.tool-pins", "stack.tools-installed", "stack.agent-cli-pins"}
    return {r.id: (r.verdict, r.evidence) for r in report.rows if r.id in ids}


def _installed_row(repo: Repo) -> Row:
    return next(r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == "stack.tools-installed")


def _refusing_tool(path: Path, stderr: str) -> None:
    """A probe that fails with `stderr` on its mind and exits 1."""
    path.write_text(f"#!/bin/sh\ncat >&2 <<'EOF'\n{stderr}\nEOF\nexit 1\n", encoding="utf-8")
    path.chmod(0o755)


def _tools_repo(repo: Repo, pins: str = _PINS, lock: str = _LOCK) -> None:
    repo.write(".beads/config.yaml", "")
    repo.write(".pre-commit-config.yaml", "repos: []\n")
    repo.write("justfile", _JUSTFILE)
    repo.write("mise.toml", pins)
    repo.write("mise.lock", lock)


def _pins(repo: Repo) -> tuple[Verdict, str]:
    return _rows(repo)["stack.tool-pins"]


def test_a_repo_with_no_tools_to_pin_is_not_applicable(repo: Repo) -> None:
    assert _pins(repo)[0] is Verdict.NOT_APPLICABLE


def test_no_mise_toml_is_not_set_up_and_names_the_tools(repo: Repo) -> None:
    _tools_repo(repo)
    (repo.root / "mise.toml").unlink()
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.NOT_SET_UP
    assert "bd" in evidence
    assert "prek" in evidence


def test_pins_and_lock_in_dot_config_are_read(repo: Repo) -> None:
    _tools_repo(repo)
    (repo.root / ".config").mkdir(exist_ok=True)
    for name in ("mise.toml", "mise.lock"):
        (repo.root / name).rename(repo.root / ".config" / name)
    assert _pins(repo)[0] is Verdict.PASSING
    (repo.root / ".config" / "mise.lock").unlink()
    assert "no mise.lock" in _pins(repo)[1]


def test_the_new_place_wins_over_the_root(repo: Repo) -> None:
    _tools_repo(repo, '[tools]\nprek = "latest"\n')
    repo.write(".config/mise.toml", _PINS)
    repo.write(".config/mise.lock", _LOCK)
    assert _pins(repo)[0] is Verdict.PASSING


def test_exact_pins_locked_with_an_install_recipe_pass(repo: Repo) -> None:
    _tools_repo(repo)
    assert _pins(repo)[0] is Verdict.PASSING


@pytest.mark.parametrize("backend", ["pipx", "uv"])
@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("2", Verdict.PASSING),
        ("2.15", Verdict.PASSING),
        ("2.15.0", Verdict.PASSING),
        ("1.2.3.4", Verdict.PASSING),
        ("v2.15", Verdict.PASSING),
        ("1!2.15", Verdict.PASSING),
        ("2.15rc1", Verdict.PASSING),
        ("2.15.post1", Verdict.PASSING),
        ("2.15.dev1", Verdict.PASSING),
        ("2.15+local.1", Verdict.PASSING),
        ("latest", Verdict.FAILING),
        ("*", Verdict.FAILING),
        ("^2.15", Verdict.FAILING),
        ("~2.15", Verdict.FAILING),
        (">=2.15", Verdict.FAILING),
        ("==2.15", Verdict.FAILING),
        ("2.*", Verdict.FAILING),
        ("2.15.*", Verdict.FAILING),
        ("2.15.0.*", Verdict.FAILING),
        ("2.15.0 || 3.0.0", Verdict.FAILING),
        ("2.15.0garbage", Verdict.FAILING),
        ("", Verdict.FAILING),
    ],
)
def test_python_pins_agree_across_both_checkpoints(repo: Repo, backend: str, version: str, expected: Verdict) -> None:
    """shelf-gjbm: a published Python release needs no invented third component."""
    key = f"{backend}:import-linter"
    _tools_repo(repo, _PINS + f'"{key}" = "{version}"\n', _LOCK + f'\n[[tools."{key}"]]\nversion = "{version}"\n')
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.tool-pins"] is expected
    assert rows["stack.mise-no-ranges"] is expected


def test_import_linter_published_version_from_mise_fixture_passes(repo: Repo) -> None:
    fixture = Path(__file__).parent / "fixtures" / "import-linter"
    shutil.copytree(fixture, repo.root, dirs_exist_ok=True)
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.tool-pins"] is Verdict.PASSING
    assert rows["stack.mise-no-ranges"] is Verdict.PASSING


@pytest.mark.parametrize("key", ["npm:example", "example"])
def test_two_component_pins_still_fail_for_other_ecosystems(repo: Repo, key: str) -> None:
    _tools_repo(repo, _PINS + f'"{key}" = "2.15"\n', _LOCK + f'\n[[tools."{key}"]]\nversion = "2.15"\n')
    rows = {r.id: r.verdict for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.tool-pins"] is Verdict.FAILING
    assert rows["stack.mise-no-ranges"] is Verdict.FAILING


def test_latest_or_a_prefix_is_not_a_pin(repo: Repo) -> None:
    _tools_repo(repo, _PINS.replace('prek = "0.5.5"', 'prek = "latest"').replace('just = "1.58.0"', 'just = "1.58"'))
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "prek 'latest'" in evidence
    assert "just '1.58'" in evidence


def test_a_tool_the_repo_runs_but_does_not_pin_fails(repo: Repo) -> None:
    _tools_repo(repo, '[tools]\nprek = "0.5.5"\njust = "1.58.0"\n')
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "bd is not pinned" in evidence


def test_a_pin_missing_from_the_lock_fails(repo: Repo) -> None:
    _tools_repo(repo, lock=_LOCK.replace('version = "0.5.5"', 'version = "0.5.4"'))
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "mise.lock" in evidence
    (repo.root / "mise.lock").unlink()
    assert "no mise.lock" in _pins(repo)[1]


def _lock_for(platforms: dict[str, tuple[str, ...]]) -> str:
    """A lock with one entry per tool, each holding the platforms given."""
    out = "lockfile_version = 3\n"
    for tool, version in (("prek", "0.5.5"), ("github:gastownhall/beads", "1.3.1"), ("just", "1.58.0"), ("conda:ffmpeg", "8.0.1")):
        if tool in platforms:
            out += f'\n[[tools."{tool}"]]\nversion = "{version}"\n'
            out += "".join(f'\n[tools."{tool}"."platforms.{p}"]\nchecksum = "sha256:x"\n' for p in platforms[tool])
    return out


def test_a_tool_locked_for_fewer_platforms_than_its_neighbours_fails(repo: Repo) -> None:
    """shelf-nbmm.140: a fresh clone on the missing platform fails `mise install --locked`."""
    both = ("macos-arm64", "linux-x64")
    _tools_repo(repo, lock=_lock_for({"prek": both, "github:gastownhall/beads": both, "just": ("macos-arm64",)}))
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "just is locked for no linux-x64" in evidence


def test_an_os_restricted_tool_needs_no_lock_entry_for_the_other_platforms(repo: Repo) -> None:
    both = ("macos-arm64", "linux-x64")
    pins = _PINS + '"conda:ffmpeg" = { version = "8.0.1", os = ["linux"] }\n'
    lock = _lock_for({"prek": both, "github:gastownhall/beads": both, "just": both, "conda:ffmpeg": ("linux-x64",)})
    _tools_repo(repo, pins, lock)
    assert _pins(repo)[0] is Verdict.PASSING


_A2KAY_PINS = _PINS + '"aqua:reteps/dockerfmt" = "0.5.4"\n"npm:dclint" = "3.1.0"\n'


def _a2kay_lock(*, dockerfmt: str) -> str:
    """a2kay after `mise lock`: dockerfmt lists the platforms it ships none for, npm:dclint has no platform data at all."""
    both = ("macos-arm64", "linux-x64", "macos-x64", "windows-x64")
    out = _lock_for({"prek": both, "github:gastownhall/beads": both, "just": both})
    out += f'\n[[tools."aqua:reteps/dockerfmt"]]\nversion = "0.5.4"\nbackend = "aqua:reteps/dockerfmt"\n{dockerfmt}'
    out += "".join(f'\n[tools."aqua:reteps/dockerfmt"."platforms.{p}"]\nchecksum = "sha256:x"\n' for p in ("macos-arm64", "linux-x64"))
    return out + '\n[[tools."npm:dclint"]]\nversion = "3.1.0"\nbackend = "npm:dclint"\n'


def test_unsupported_platforms_and_platformless_backends_are_a_legitimate_lock_state(repo: Repo) -> None:
    """shelf-nbmm.205: `mise lock` wrote this on a2kay and the row still failed after it."""
    _tools_repo(repo, _A2KAY_PINS, _a2kay_lock(dockerfmt='unsupported_platforms = ["macos-x64", "windows-x64"]\n'))
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.PASSING, evidence


def test_a_platform_neither_locked_nor_declared_unsupported_still_fails_and_the_fix_keeps_tracked_lock_files(repo: Repo) -> None:
    _tools_repo(repo, _A2KAY_PINS, _a2kay_lock(dockerfmt='unsupported_platforms = ["windows-x64"]\n'))
    repo.write(".config/mise/locks/npm-dclint/3.1.0/aube-lock.yaml", "lock: 1\n")
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "aqua:reteps/dockerfmt is locked for no macos-x64" in evidence
    assert "npm:dclint" not in evidence
    assert "git checkout -- .config/mise/locks" in evidence


def test_a_platform_gap_without_tracked_lock_files_names_plain_mise_lock(repo: Repo) -> None:
    _tools_repo(repo, _A2KAY_PINS, _a2kay_lock(dockerfmt=""))
    assert "git checkout" not in _pins(repo)[1]


def test_no_recipe_installing_the_lock_fails(repo: Repo) -> None:
    _tools_repo(repo)
    repo.write("justfile", "check:\n    true\n")
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "mise install --locked" in evidence


def test_just_from_the_rust_just_dev_dependency_is_not_pinned_again(repo: Repo) -> None:
    _tools_repo(repo, _PINS.replace('just = "1.58.0"\n', "") + _EDIT_PINS, _LOCK + _EDIT_LOCK)
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n\n[dependency-groups]\ndev = ["rust-just==1.58.0"]\n')
    assert _pins(repo)[0] is Verdict.PASSING
    _tools_repo(repo)
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "just is pinned twice" in evidence


def test_the_uv_pin_must_meet_uvs_required_version(repo: Repo) -> None:
    _tools_repo(repo, _PINS + 'uv = "0.9.0"\n', _LOCK + '\n[[tools.uv]]\nversion = "0.9.0"\n')
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n\n[tool.uv]\nrequired-version = ">=0.10.12"\n')
    repo.write("uv.lock", "")
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "required-version" in evidence


def test_the_godot_pin_must_equal_the_csproj_sdk(repo: Repo) -> None:
    godot = '[tools."github:godotengine/godot"]\nversion = "4.7.1-stable"\nrename_exe = "godot"\n'
    _tools_repo(repo, _PINS + godot, _LOCK + '\n[[tools."github:godotengine/godot"]]\nversion = "4.7.1-stable"\n')
    repo.write("src/Game/project.godot", 'config/features=PackedStringArray("4.7", "C#")\n')
    repo.write("src/Game/Game.csproj", '<Project Sdk="Godot.NET.Sdk/4.7.2"></Project>\n')
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "Godot.NET.Sdk/4.7.2" in evidence


def test_an_installed_tool_at_another_version_fails_the_audit(repo: Repo) -> None:
    _tools_repo(repo)
    repo.fake_tool(repo.bin_dir / "bd", "bd version 1.1.2 (dev)")
    repo.fake_tool(repo.bin_dir / "prek", "prek 0.5.5")
    repo.fake_tool(repo.bin_dir / "just", "just 1.58.0")
    verdict, evidence = _rows(repo, audit=True)["stack.tools-installed"]
    assert verdict is Verdict.FAILING
    assert "bd 1.1.2" in evidence
    assert "prek" not in evidence
    repo.fake_tool(repo.bin_dir / "bd", "bd version 1.3.1 (dev)")
    assert _rows(repo, audit=True)["stack.tools-installed"][0] is Verdict.PASSING


def test_the_installed_versions_are_audit_only(repo: Repo) -> None:
    _tools_repo(repo)
    assert "stack.tools-installed" not in _rows(repo)


@pytest.mark.parametrize("tool", ["uv", "just", "prek", "bd", "godot"])
def test_an_untrusted_mise_config_is_a_trust_finding_not_a_missing_install(repo: Repo, tool: str) -> None:
    # Live run #6: every probe refused over the untrusted mise.toml and the audit said "not installed" three times.
    # The stderr line carries a mise version; it is the cause, never this tool's version.
    repo.write("mise.toml", f'[tools]\n{tool} = "1.2.3"\n')
    _refusing_tool(repo.bin_dir / tool, f"mise 2025.10.12 ERROR: {repo.root}/mise.toml is not trusted, run `mise trust`")
    row = _installed_row(repo)
    assert row.verdict is Verdict.FAILING
    assert "is not installed" not in row.evidence
    assert "not trusted" in row.evidence
    assert f"{tool} 2025.10.12" not in row.evidence
    assert "(pin" not in row.evidence
    assert "mise trust" in row.remediation
    assert "mise install" not in row.remediation
    assert row.fixed_by is FixedBy.OWNER


def test_a_probe_failing_for_another_reason_is_still_not_installed(repo: Repo) -> None:
    _tools_repo(repo)
    repo.fake_tool(repo.bin_dir / "prek", "prek 0.5.5")
    repo.fake_tool(repo.bin_dir / "just", "just 1.58.0")
    _refusing_tool(repo.bin_dir / "bd", "dyld[123]: Library not loaded: libbeads.dylib")
    row = _installed_row(repo)
    assert row.verdict is Verdict.FAILING
    assert "bd is not installed" in row.evidence
    assert "trust" not in row.evidence
    assert row.fixed_by is not FixedBy.OWNER


def test_git_lfs_is_not_asked_for_in_mise_even_when_gitattributes_uses_lfs(repo: Repo) -> None:
    # a consumer: a mise shim for git-lfs breaks `git clone` of an untrusted checkout (git runs it as a filter before `mise trust`).
    _tools_repo(repo)
    repo.write(".gitattributes", "*.png filter=lfs diff=lfs merge=lfs -text\n")
    assert _rows(repo)["stack.tool-pins"][0] is Verdict.PASSING


def test_git_lfs_pinned_in_mise_is_flagged_with_the_reason(repo: Repo) -> None:
    _tools_repo(repo, _PINS + 'git-lfs = "3.7.1"\n', _LOCK + '\n[[tools.git-lfs]]\nversion = "3.7.1"\n')
    verdict, evidence = _rows(repo)["stack.tool-pins"]
    assert verdict is Verdict.FAILING
    assert "git-lfs" in evidence
    assert "git clone" in evidence


_EDIT_PINS = 'ripgrep = "16.0.0"\nast-grep = "0.51.3"\n'
_EDIT_LOCK = '\n[[tools.ripgrep]]\nversion = "16.0.0"\n\n[[tools.ast-grep]]\nversion = "0.51.3"\n'


def _code_repo(repo: Repo, pins: str = _PINS, lock: str = _LOCK) -> None:
    """A repo with a code stack (python + uv): the tools agents edit with are then required too."""
    _tools_repo(repo, pins + 'uv = "0.13.0"\n', lock + '\n[[tools.uv]]\nversion = "0.13.0"\n')
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("uv.lock", "")


def test_a_code_repo_must_pin_rg_and_ast_grep(repo: Repo) -> None:
    """Agents search with rg and bulk-edit with ast-grep; an unpinned one sends them hunting for a binary on disk."""
    _code_repo(repo)
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "rg is not pinned" in evidence
    assert "ast-grep is not pinned" in evidence


def test_a_code_repo_pinning_rg_and_ast_grep_passes(repo: Repo) -> None:
    _code_repo(repo, _PINS + _EDIT_PINS, _LOCK + _EDIT_LOCK)
    assert _pins(repo)[0] is Verdict.PASSING


def test_a_repo_with_no_code_stack_is_not_asked_for_rg_and_ast_grep(repo: Repo) -> None:
    _tools_repo(repo)
    assert _pins(repo)[0] is Verdict.PASSING


def test_the_audit_asks_rg_and_ast_grep_their_version(repo: Repo) -> None:
    _code_repo(repo, _PINS + _EDIT_PINS, _LOCK + _EDIT_LOCK)
    for tool, said in (("bd", "bd version 1.3.1 (dev)"), ("prek", "prek 0.5.5"), ("just", "just 1.58.0"), ("uv", "uv 0.13.0")):
        repo.fake_tool(repo.bin_dir / tool, said)
    repo.fake_tool(repo.bin_dir / "rg", "ripgrep 14.1.1")
    repo.fake_tool(repo.bin_dir / "ast-grep", "ast-grep 0.51.3")
    verdict, evidence = _rows(repo, audit=True)["stack.tools-installed"]
    assert verdict is Verdict.FAILING
    assert "rg 14.1.1 (pin 16.0.0)" in evidence
    assert "ast-grep" not in evidence


def test_a_python_repo_may_run_bare_just_pinned_in_mise(repo: Repo) -> None:
    """`just` from mise (no rust-just dev dependency) is a first-class runner: pinned once, the repo's gate resolves with it."""
    _tools_repo(repo, _PINS + _EDIT_PINS + 'uv = "0.13.0"\n', _LOCK + _EDIT_LOCK + '\n[[tools.uv]]\nversion = "0.13.0"\n')
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("uv.lock", "")
    assert _pins(repo)[0] is Verdict.PASSING
    gate = {r.id: r.verdict for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert gate["gate.runner"] is Verdict.PASSING


def _agents(repo: Repo) -> tuple[Verdict, str]:
    return _rows(repo)["stack.agent-cli-pins"]


@pytest.mark.parametrize(
    "entry",
    [
        'codex = "0.40.0"',
        'opencode = "1.2.3"',
        '"npm:@openai/codex" = "0.40.0"',
        '"npm:@anthropic-ai/claude-code" = "2.0.1"',
        'gemini = "0.3.1"',
    ],
)
def test_pinning_a_self_updating_agent_cli_fails_and_names_the_reason(repo: Repo, entry: str) -> None:
    _tools_repo(repo, _PINS + entry + "\n")
    verdict, evidence = _agents(repo)
    assert verdict is Verdict.FAILING
    assert "updates itself" in evidence


def test_a_repo_pinning_no_agent_cli_passes_the_agent_row(repo: Repo) -> None:
    _tools_repo(repo)
    assert _agents(repo)[0] is Verdict.PASSING


def test_a_repo_with_no_mise_toml_has_no_agent_row_to_judge(repo: Repo) -> None:
    assert _agents(repo)[0] is Verdict.NOT_APPLICABLE


def test_an_agent_cli_in_the_pins_does_not_fail_tool_pins_itself(repo: Repo) -> None:
    _tools_repo(repo, _PINS + 'codex = "0.40.0"\n', _LOCK + '\n[[tools.codex]]\nversion = "0.40.0"\n')
    assert _pins(repo)[0] is Verdict.PASSING


def test_a_floor_for_git_is_accepted_and_needs_no_lock_entry(repo: Repo) -> None:
    _tools_repo(repo, _PINS + 'git = ">=2.40"\n')
    assert _pins(repo)[0] is Verdict.PASSING


def test_a_floor_for_a_build_tool_is_still_not_a_pin(repo: Repo) -> None:
    _tools_repo(repo, _PINS.replace('prek = "0.5.5"', 'prek = ">=0.5"'))
    verdict, evidence = _pins(repo)
    assert verdict is Verdict.FAILING
    assert "prek '>=0.5' is not an exact version" in evidence


def test_the_installed_git_must_meet_its_floor(repo: Repo) -> None:
    _tools_repo(repo, _PINS + 'git = ">=2.40"\n')
    repo.fake_tool(repo.bin_dir / "bd", "bd version 1.3.1 (dev)")
    repo.fake_tool(repo.bin_dir / "prek", "prek 0.5.5")
    repo.fake_tool(repo.bin_dir / "just", "just 1.58.0")
    repo.fake_tool(repo.bin_dir / "git", "git version 2.39.5")
    verdict, evidence = _rows(repo, audit=True)["stack.tools-installed"]
    assert verdict is Verdict.FAILING
    assert "git 2.39.5 (floor >=2.40)" in evidence
    repo.fake_tool(repo.bin_dir / "git", "git version 2.51.0")
    assert _rows(repo, audit=True)["stack.tools-installed"][0] is Verdict.PASSING


def _rust_just_repo(repo: Repo, minimum: str) -> None:
    pins = _PINS.replace('just = "1.58.0"\n', "") + _EDIT_PINS
    _tools_repo(repo, pins, _LOCK + _EDIT_LOCK)
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n\n[dependency-groups]\ndev = ["rust-just==1.58.0"]\n')
    repo.write("justfile", f"set minimum-version := '{minimum}'\n\n{_JUSTFILE}")
    for tool, said in (("bd", "bd version 1.3.1 (dev)"), ("prek", "prek 0.5.5"), ("rg", "ripgrep 16.0.0"), ("ast-grep", "ast-grep 0.51.3")):
        repo.fake_tool(repo.bin_dir / tool, said)


def test_an_installed_just_below_the_rendered_minimum_fails_naming_both(repo: Repo) -> None:
    _rust_just_repo(repo, "1.59.0")
    repo.fake_tool(repo.bin_dir / "just", "just 1.58.0")
    verdict, evidence = _rows(repo, audit=True)["stack.tools-installed"]
    assert verdict is Verdict.FAILING
    assert "just 1.58.0" in evidence
    assert "minimum-version 1.59.0" in evidence


def test_the_just_remedy_names_the_one_source_not_the_other(repo: Repo) -> None:
    _rust_just_repo(repo, "1.59.0")
    repo.fake_tool(repo.bin_dir / "just", "just 1.58.0")
    fix = _installed_row(repo).remediation
    assert "uv sync" in fix
    assert "just tools" not in fix


def test_an_installed_just_meeting_the_rendered_minimum_passes(repo: Repo) -> None:
    _rust_just_repo(repo, "1.58.0")
    repo.fake_tool(repo.bin_dir / "just", "just 1.58.0")
    assert _rows(repo, audit=True)["stack.tools-installed"][0] is Verdict.PASSING
