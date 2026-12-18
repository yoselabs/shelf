"""Stack rows judged from profile data."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import FixedBy, Verdict
from blueprint.profile import detect_stacks
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_PYPROJECT = """[project]
name = "x"
requires-python = ">=3.12"

[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["ALL"]
"""
_MAKEFILE = "check: lint\nlint:\n\tuv lock --check\n\tuv run ruff format --check .\n\tuv run ruff check .\n"


def _rows(repo: Repo) -> dict[str, tuple[Verdict, str, bool]]:
    return {r.id: (r.verdict, r.evidence, r.blueprint_gap) for r in run(repo.root, concern="stack", env=repo.env).rows}


def _python_repo(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")
    repo.write("justfile", _MAKEFILE)


def test_a_role_configured_and_run_by_the_gate_passes(repo: Repo) -> None:
    _python_repo(repo)
    rows = _rows(repo)
    assert rows["stack.python-uv.formatter"][0] is Verdict.PASSING
    assert rows["stack.python-uv.linter"][0] is Verdict.PASSING
    assert rows["stack.python-uv.toolchain"][0] is Verdict.PASSING


@pytest.mark.parametrize("ruff", ["uv run --locked ruff", "uv run ruff", "ruff"])
@pytest.mark.parametrize(("role", "args"), [("linter", "check"), ("formatter", "format --check")])
@pytest.mark.parametrize(("prefix", "verdict"), [("", Verdict.PASSING), ("# ", Verdict.FAILING), ("echo ", Verdict.FAILING)])
def test_ruff_counts_only_when_the_gate_runs_it(repo: Repo, *, ruff: str, role: str, args: str, prefix: str, verdict: Verdict) -> None:
    _python_repo(repo)
    repo.write("justfile", "")
    repo.write("justfile", f"check:\n    {prefix}{ruff} {args} .\n    true\n")
    assert _rows(repo)[f"stack.python-uv.{role}"][0] is verdict


@pytest.mark.parametrize("ruff", ['uv tool run "ruff@$(just pin ruff)"', "uv tool run ruff@0.9.1", "uvx ruff@0.9.1"])
@pytest.mark.parametrize(("role", "args"), [("linter", "check"), ("formatter", "format --check")])
def test_ruff_fetched_at_gate_time_is_not_the_gate_running_it(repo: Repo, *, ruff: str, role: str, args: str) -> None:
    """Owner 2026-12-18 (.17): ruff is a locked dev dependency; `uv tool run` and `uvx` write uv's global tool dir."""
    _python_repo(repo)
    repo.write("justfile", f"check:\n    {ruff} {args} .\n    true\n")
    assert _rows(repo)[f"stack.python-uv.{role}"][0] is Verdict.FAILING


@pytest.mark.parametrize("config_path", ["pyproject.toml", "ruff.toml", ".ruff.toml"])
@pytest.mark.parametrize("role", ["formatter", "linter"])
def test_ruff_config_locations_pass_formatter_and_linter(repo: Repo, config_path: str, role: str) -> None:
    # shelf-fo0g: standalone ruff config must count just like pyproject tables.
    _python_repo(repo)
    if config_path != "pyproject.toml":
        repo.write("pyproject.toml", '[project]\nname = "x"\nrequires-python = ">=3.12"\n')
        repo.write(config_path, 'line-length = 100\n\n[lint]\nselect = ["ALL"]\n')
    assert _rows(repo)[f"stack.python-uv.{role}"][0] is Verdict.PASSING


@pytest.mark.parametrize("config_path", ["ruff.toml", ".ruff.toml"])
@pytest.mark.parametrize("config", ["", "line-length = 100\n"])
def test_ruff_config_without_lint_table_does_not_set_up_linter(repo: Repo, config_path: str, config: str) -> None:
    # shelf-fo0g: the config file's existence alone proves no lint setting.
    _python_repo(repo)
    repo.write("pyproject.toml", '[project]\nname = "x"\nrequires-python = ">=3.12"\n')
    repo.write(config_path, config)
    assert _rows(repo)["stack.python-uv.linter"][0] is Verdict.NOT_SET_UP


@pytest.mark.parametrize("config_path", ["pyproject.toml", "pyrefly.toml"])
@pytest.mark.parametrize(
    ("config", "verdict"),
    [
        ('preset = "strict"\nuse-ignore-files = false\n', Verdict.PASSING),
        ('preset = "strict"\n', Verdict.NOT_SET_UP),
        ("use-ignore-files = false\n", Verdict.NOT_SET_UP),
        ('preset = "default"\nuse-ignore-files = false\n', Verdict.NOT_SET_UP),
        ("", Verdict.NOT_SET_UP),
    ],
)
def test_pyrefly_config_locations_require_strict_preset_and_ignore_files_disabled(
    repo: Repo, config_path: str, config: str, verdict: Verdict
) -> None:
    # shelf-fo0g: both config locations must preserve every types requirement.
    _python_repo(repo)
    repo.write("justfile", _MAKEFILE + "\tuv run pyrefly check\n")
    if config_path == "pyproject.toml":
        repo.write(config_path, _PYPROJECT + "\n[tool.pyrefly]\n" + config)
    else:
        repo.write(config_path, config)
    assert _rows(repo)["stack.python-uv.types"][0] is verdict


def test_a_justfile_gate_is_read_through_its_graph_and_a_recipe_nothing_reaches_does_not_count(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", "")
    gate = 'check: (gate "lint")\n\n[private]\ngate target:\n    just {{ target }}\n\n'
    repo.write("justfile", gate + "lint:\n    uv lock --check\n    uv run ruff format --check .\n    uv run ruff check .\n")
    assert _rows(repo)["stack.python-uv.formatter"][0] is Verdict.PASSING
    repo.write("justfile", "check:\n    true\n\nlint:\n    uv run ruff format --check .\n    uv run ruff check .\n")
    assert _rows(repo)["stack.python-uv.formatter"][0] is Verdict.FAILING


def test_a_gate_without_the_lock_check_fails_the_toolchain(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", _MAKEFILE.replace("\tuv lock --check\n", ""))
    verdict, evidence, _ = _rows(repo)["stack.python-uv.toolchain"]
    assert verdict is Verdict.FAILING
    assert "uv lock --check" in evidence


def test_a_role_configured_but_not_in_the_gate_fails(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", "check:\n\tuv run ruff check .\n")
    verdict, evidence, _ = _rows(repo)["stack.python-uv.formatter"]
    assert verdict is Verdict.FAILING
    assert "ruff format --check" in evidence


def test_a_role_with_no_config_is_not_set_up_and_says_what_to_install(repo: Repo) -> None:
    _python_repo(repo)
    run_ = run(repo.root, concern="stack", env=repo.env)
    types = next(r for r in run_.rows if r.id == "stack.python-uv.types")
    assert types.verdict is Verdict.NOT_SET_UP
    assert "pyrefly" in types.remediation


@pytest.mark.parametrize(
    ("configured", "verdict"),
    [(False, Verdict.NOT_SET_UP), (True, Verdict.FAILING)],
)
def test_a_red_row_from_a_provisional_profile_is_the_owners_to_fix(repo: Repo, configured: bool, verdict: Verdict) -> None:
    # shelf-fkx: provisional recipes applied on a blanket yes broke consumer clones (shelf-o5a) and packages (shelf-ir7).
    _dotnet_repo(repo)
    if configured:
        repo.write(".config/dotnet-tools.json", '{"tools": {"csharpier": {"version": "1.3.0"}}}')
    repo.write("justfile", "check:\n    true\n")
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == "stack.dotnet.formatter")
    assert row.verdict is verdict
    assert row.fixed_by is FixedBy.OWNER
    assert row.evidence.startswith("unproven-standard: ")
    assert row.remediation.startswith("unproven-standard: ")
    assert "csharpier" in row.remediation  # the recipe keeps its text under the prefix


def test_a_green_row_from_a_provisional_profile_stays_the_agents(repo: Repo) -> None:
    repo.write("hosts/bee/flake.nix", "{ }")
    repo.write("hosts/bee/flake.lock", "{}")
    repo.write("justfile", "check:\n    nix flake lock --no-update-lock-file path:hosts/bee\n")
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == "stack.nix.toolchain")
    assert row.verdict is Verdict.PASSING
    assert row.fixed_by is FixedBy.AGENT
    assert "unproven-standard" not in row.evidence


def test_a_red_row_from_an_evidenced_profile_stays_the_agents(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", "check:\n\tuv run ruff check .\n")
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == "stack.python-uv.formatter")
    assert row.verdict is Verdict.FAILING
    assert row.fixed_by is FixedBy.AGENT
    assert "unproven-standard" not in row.evidence


def test_the_profile_row_lists_the_expected_toolset(repo: Repo) -> None:
    _python_repo(repo)
    verdict, evidence, _ = _rows(repo)["stack.python-uv.profile"]
    assert verdict is Verdict.PASSING
    assert "formatter: ruff format" in evidence
    assert "types: pyrefly" in evidence


def test_a_stack_without_a_profile_fails_blueprint_with_a_clear_error(repo: Repo) -> None:
    # Owner 2026-11-19: "stack X found, no profile" is an error, never silence and never a pass.
    repo.write("pyproject.toml", _PYPROJECT)  # no uv.lock: the `python` stack, which has no profile
    result = run(repo.root, concern="stack", env=repo.env)
    row = next(r for r in result.rows if r.id == "stack.python.profile")
    assert row.verdict is Verdict.FAILING
    assert not row.blueprint_gap
    assert "stack python found, no profile" in row.evidence
    assert result.exit_code != 0


def test_a_justified_override_is_the_only_way_past_a_stack_without_a_profile(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "stack.python.profile"\nreason = "legacy script folder"\ndecided_by = "owner"\nexpires = 2099-01-01\n',
    )
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == "stack.python.profile")
    assert row.verdict is Verdict.PASSING


@pytest.mark.parametrize(("manifest", "stack"), [("package.json", "node")])
def test_node_has_a_profile_with_an_architecture_row(repo: Repo, manifest: str, stack: str) -> None:
    repo.write(manifest, "{}")
    rows = _rows(repo)
    assert rows[f"stack.{stack}.profile"][0] is Verdict.PASSING
    assert rows[f"stack.{stack}.architecture"][0] is Verdict.NOT_SET_UP


def test_untested_and_na_cut_roles_are_not_checkpoints(repo: Repo) -> None:
    # checkpoint-review.md: framework ci and embedded-script-lint are `untested` or `na` everywhere; they project no row.
    repo.write("Game/ProjectSettings/ProjectVersion.txt", "m_EditorVersion: 6000.3.2f1\n")
    ids = {r.id for r in run(repo.root, concern="framework", env=repo.env).rows}
    assert "framework.unity.embedded-script-lint" not in ids
    assert "framework.unity.ci" not in ids
    assert "framework.unity.tests" in ids


def test_the_architecture_role_wants_import_linter_configured_and_run_by_the_gate(repo: Repo) -> None:
    _python_repo(repo)
    verdict, evidence, _ = _rows(repo)["stack.python-uv.architecture"]
    assert verdict is Verdict.NOT_SET_UP
    assert "[tool.importlinter" in evidence
    repo.write("pyproject.toml", _PYPROJECT + '\n[tool.importlinter]\nroot_packages = ["x"]\n')
    assert _rows(repo)["stack.python-uv.architecture"][0] is Verdict.FAILING  # configured, not in the gate
    repo.write("justfile", _MAKEFILE.replace("check: lint", "check: lint arch") + "arch:\n\tuv run lint-imports\n")
    assert _rows(repo)["stack.python-uv.architecture"][0] is Verdict.PASSING


def test_check_all_counts_as_the_gate(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", _MAKEFILE + "check-all: lint cov\ncov:\n\tuv run pytest --cov-fail-under=80\n")
    assert _rows(repo)["stack.python-uv.coverage"][0] is Verdict.PASSING


@pytest.mark.parametrize(
    ("settings", "command", "expected"),
    [
        ('coverage = "coverage"\nfloor = 80\n[tool.blueprint.test.units.core]\npaths = ["tests"]', "test", Verdict.PASSING),
        ('coverage = "pytest-cov"\nfloor = 80\n[tool.blueprint.test.units.core]\npaths = ["tests"]', "test", Verdict.PASSING),
        ('coverage = "coverage"\nfloor = 80', "test", Verdict.FAILING),
        ('floor = 80\n[tool.blueprint.test.units.core]\npaths = ["tests"]', "test", Verdict.NOT_SET_UP),
        ('coverage = "coverage"\n[tool.blueprint.test.units.core]\npaths = ["tests"]', "test", Verdict.FAILING),
        ('coverage = "coverage"\nfloor = 80\n[tool.blueprint.test.units.core]\npaths = ["tests"]', "format", Verdict.FAILING),
    ],
)
def test_unit_floor_requires_measured_units_and_the_gate_test_command(repo: Repo, settings: str, command: str, expected: Verdict) -> None:
    _gate_with_cov(repo, f"uv run blueprint gate {command}", pyproject=_PYPROJECT + f"\n[tool.blueprint.test]\n{settings}\n")
    assert _rows(repo)["stack.python-uv.coverage"][0] is expected


def _gate_with_cov(repo: Repo, recipe: str, *, pyproject: str = _PYPROJECT) -> None:
    _python_repo(repo)
    repo.write("pyproject.toml", pyproject)
    repo.write("justfile", f"check: lint cov\n{_MAKEFILE.split(chr(10), 1)[1]}cov:\n\t{recipe}\n")


@pytest.mark.parametrize(
    "recipe",
    [
        "coverage run -m pytest -p no:cov && coverage report --fail-under=90",
        "coverage run -m pytest && coverage report -m --fail-under 90",
    ],
)
def test_coverage_py_floor_on_the_command_line_counts_as_a_floor(repo: Repo, recipe: str) -> None:
    # a consumer: pytest-cov breaks duckdb's lazy C-extension import, so the floor is coverage.py's own.
    _gate_with_cov(repo, recipe)
    assert _rows(repo)["stack.python-uv.coverage"][0] is Verdict.PASSING


def test_coverage_py_floor_in_pyproject_counts_when_the_gate_reports(repo: Repo) -> None:
    _gate_with_cov(repo, "coverage run -m pytest && coverage report", pyproject=_PYPROJECT + "\n[tool.coverage.report]\nfail_under = 90\n")
    assert _rows(repo)["stack.python-uv.coverage"][0] is Verdict.PASSING


@pytest.mark.parametrize(
    ("recipe", "pyproject"),
    [
        ("coverage run -m pytest && coverage report", _PYPROJECT),
        # a floor in pyproject is never read when the gate only measures and never reports
        ("coverage run -m pytest", _PYPROJECT + "\n[tool.coverage.report]\nfail_under = 90\n"),
    ],
)
def test_coverage_with_no_enforced_floor_still_fails(repo: Repo, recipe: str, pyproject: str) -> None:
    _gate_with_cov(repo, recipe, pyproject=pyproject)
    verdict, evidence, _ = _rows(repo)["stack.python-uv.coverage"]
    assert verdict is Verdict.FAILING
    assert "fail-under" in evidence


def _dotnet_repo(repo: Repo, roll_forward: str = "latestPatch") -> None:
    repo.write(
        "global.json",
        f'{{"sdk": {{"version": "10.0.301", "rollForward": "{roll_forward}"}}, "test": {{"runner": "Microsoft.Testing.Platform"}}}}',
    )
    repo.write(
        "Directory.Build.props",
        "<Project><PropertyGroup><RestorePackagesWithLockFile>true</RestorePackagesWithLockFile></PropertyGroup></Project>",
    )
    repo.write("src/App/App.csproj", "<Project/>")


def _two_installs(repo: Repo, *, on_path: str, elsewhere: str) -> None:
    """Homebrew's dotnet on PATH, the official installer's in /usr/local/share/dotnet (the one Godot's editor resolves)."""
    repo.fake_tool(repo.bin_dir / "dotnet", f"{on_path} [/opt/homebrew/sdk]")
    repo.fake_tool(repo.sysroot / "usr/local/share/dotnet/dotnet", f"{elsewhere} [/usr/local/share/dotnet/sdk]")


def test_the_profile_row_names_the_file_that_set_the_stack(repo: Repo) -> None:
    _dotnet_repo(repo)
    assert "detected from src/App/App.csproj" in _rows(repo)["stack.dotnet.profile"][1]


def test_a_global_json_a_second_dotnet_install_cannot_satisfy_fails_naming_both(repo: Repo) -> None:
    # a consumer: pinned the PATH install's 10.0.301 latestPatch; Godot's editor used 10.0.401 and its build exited 155.
    _dotnet_repo(repo)
    _two_installs(repo, on_path="10.0.301", elsewhere="10.0.401")
    verdict, evidence, _ = _rows(repo)["stack.dotnet.toolchain"]
    assert verdict is Verdict.FAILING
    assert str(repo.bin_dir / "dotnet") in evidence
    assert "usr/local/share/dotnet/dotnet" in evidence
    assert "10.0.401" in evidence


@pytest.mark.parametrize(
    ("roll_forward", "on_path", "elsewhere"),
    [
        ("latestFeature", "10.0.301", "10.0.401"),  # the policy admits the newer feature band
        ("latestPatch", "10.0.301", "10.0.302"),  # same feature band, a newer patch
        ("latestPatch", "10.0.301", "10.0.301"),
    ],
)
def test_installs_that_each_carry_an_accepted_sdk_pass(repo: Repo, roll_forward: str, on_path: str, elsewhere: str) -> None:
    _dotnet_repo(repo, roll_forward)
    _two_installs(repo, on_path=on_path, elsewhere=elsewhere)
    assert _rows(repo)["stack.dotnet.toolchain"][0] is Verdict.PASSING


def test_the_one_install_there_is_must_satisfy_the_pin_too(repo: Repo) -> None:
    _dotnet_repo(repo, "disable")
    repo.fake_tool(repo.bin_dir / "dotnet", "10.0.302 [/opt/homebrew/sdk]")
    assert _rows(repo)["stack.dotnet.toolchain"][0] is Verdict.FAILING


def test_flake_nix_in_a_subfolder_detects_the_nix_stack(repo: Repo) -> None:
    # Host flakes in subfolders, none at the root.
    repo.write("hosts/bee/flake.nix", "{ }")
    repo.write("hosts/sol/flake.nix", "{ }")
    repo.write("hosts/bee/flake.lock", "{}")
    rows = _rows(repo)
    assert "detected from hosts/bee/flake.nix, hosts/sol/flake.nix" in rows["stack.nix.profile"][1]
    assert "stack.nix.coverage" not in rows  # na for the stack: not a checkpoint
    assert rows["stack.nix.tests"][0] is Verdict.NOT_SET_UP  # the eval tier: tests/nix/*.nix


def test_many_compose_files_make_one_compose_table(repo: Repo) -> None:
    for name in ("web", "proxy", "media"):
        repo.write(f"stacks/{name}/compose.yml", "services: {}")
    rows = _rows(repo)
    assert [k for k in rows if k.endswith(".profile")] == ["stack.compose.profile"]
    assert "stacks/media/compose.yml" in rows["stack.compose.profile"][1]


def test_a_nix_host_eval_in_the_gate_passes_the_types_row(repo: Repo) -> None:
    repo.write("hosts/bee/flake.nix", "{ }")
    repo.write("tools/check-host.sh", "#!/bin/sh\n")
    repo.write("justfile", "check: check-host\ncheck-host:\n    bash tools/check-host.sh bee\n")
    assert _rows(repo)["stack.nix.types"][0] is Verdict.PASSING


def test_a_nix_host_eval_outside_the_gate_fails_the_types_row(repo: Repo) -> None:
    repo.write("hosts/bee/flake.nix", "{ }")
    repo.write("tools/check-host.sh", "#!/bin/sh\n")
    repo.write("justfile", "check:\n    true\ncheck-host:\n    bash tools/check-host.sh bee\n")
    assert _rows(repo)["stack.nix.types"][0] is Verdict.FAILING


_COVERLET = '<PackageVersion Include="coverlet.MTP" Version="10.1.0" />'
_MS_COVERAGE = '<PackageVersion Include="Microsoft.Testing.Extensions.CodeCoverage" Version="18.12.0" />'


def _coverage_files(repo: Repo, collector: str = _COVERLET) -> None:
    repo.write("App.sln", "")
    repo.write("Directory.Packages.props", collector)
    repo.write(".config/dotnet-tools.json", '{"tools": {"dotnet-reportgenerator-globaltool": {"version": "5.5.11"}}}')
    repo.write("coverage-floor.json", '{"line": 89.0, "branch": 75.0}')
    repo.write("tools/check_coverage.py", "")


def test_dotnet_coverage_floor_run_by_the_gate_passes(repo: Repo) -> None:
    _coverage_files(repo)
    repo.write("justfile", "check: coverage\ncoverage:\n    python3 tools/check_coverage.py cov/Summary.json coverage-floor.json\n")
    assert _rows(repo)["stack.dotnet.coverage"][0] is Verdict.PASSING


@pytest.mark.parametrize(
    ("collector", "verdict"), [(_COVERLET, Verdict.PASSING), (_MS_COVERAGE, Verdict.PASSING), ("", Verdict.NOT_SET_UP)]
)
def test_dotnet_coverage_accepts_either_collector(repo: Repo, collector: str, verdict: Verdict) -> None:
    # a consumer measured Microsoft.Testing.Extensions.CodeCoverage against coverlet.MTP: same coverage, faster (owner ruling 2026-10-29).
    _coverage_files(repo, collector)
    repo.write("justfile", "check: coverage\ncoverage:\n    python3 tools/check_coverage.py cov/Summary.json coverage-floor.json\n")
    assert _rows(repo)["stack.dotnet.coverage"][0] is verdict


def test_dotnet_coverage_collector_alone_passes_without_a_floor(repo: Repo) -> None:
    # Owner 2026-10-30: coverage is not a prerequisite; the collector stays for a project that selects tests by coverage.
    repo.write("App.sln", "")
    repo.write("Directory.Packages.props", _MS_COVERAGE)
    repo.write("justfile", "check:\n    true\n")
    assert _rows(repo)["stack.dotnet.coverage"][0] is Verdict.PASSING


def test_a_role_nothing_configures_and_the_gate_never_runs_is_not_set_up(repo: Repo) -> None:
    # a consumer (shelf-8bi): no deptry anywhere, yet the row read "deptry set up, but the gate never runs it".
    _python_repo(repo)
    verdict, evidence, _ = _rows(repo)["stack.python-uv.dependencies"]
    assert verdict is Verdict.NOT_SET_UP
    assert "set up, but" not in evidence


_HOOKS = """repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.15.0
    hooks:
      - id: ruff
      - id: ruff-format
  - repo: local
    hooks:
      - id: deps
        entry: uv run deptry .
        language: system
"""


def test_checks_a_make_gate_runs_through_pre_commit_count_as_run(repo: Repo) -> None:
    # a consumer (shelf-0kz): `make check` -> `make lint` -> `pre-commit run --all-files`; every tool lives in the hook config.
    _python_repo(repo)
    repo.write("justfile", "check: lint\nlint:\n\tuvx pre-commit run --all-files\n")
    repo.write(".pre-commit-config.yaml", _HOOKS)
    rows = _rows(repo)
    assert rows["stack.python-uv.linter"][0] is Verdict.PASSING
    assert rows["stack.python-uv.formatter"][0] is Verdict.PASSING
    assert rows["stack.python-uv.dependencies"][0] is Verdict.PASSING


def test_a_hook_config_the_gate_never_runs_counts_for_nothing(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".pre-commit-config.yaml", _HOOKS)
    verdict, evidence, _ = _rows(repo)["stack.python-uv.linter"]
    assert verdict is Verdict.FAILING
    assert "the gate never runs" in evidence


def test_an_unpinned_nix_image_fails_the_nix_toolchain(repo: Repo) -> None:
    # a consumer (shelf-2hs): tools/check-host.sh ran `nixos/nix:latest`, which the row's own statement forbids.
    repo.write("hosts/bee/flake.nix", "{ }")
    repo.write("hosts/bee/flake.lock", "{}")
    repo.write("justfile", "check:\n    nix flake lock --no-update-lock-file path:hosts/bee\n")
    assert _rows(repo)["stack.nix.toolchain"][0] is Verdict.PASSING
    repo.write("tools/check-host.sh", "docker run --rm nixos/nix:latest nix eval x\n")
    verdict, evidence, _ = _rows(repo)["stack.nix.toolchain"]
    assert verdict is Verdict.NOT_SET_UP
    assert "nixos/nix:latest" in evidence


def test_pyrefly_must_not_read_ignore_files(repo: Repo) -> None:
    # a consumer: in a worktree under .claude/worktrees/ (excluded by .git/info/exclude) pyrefly matched no file and passed.
    _python_repo(repo)
    repo.write("pyproject.toml", _PYPROJECT + '\n[tool.pyrefly]\npreset = "strict"\n')
    verdict, evidence, _ = _rows(repo)["stack.python-uv.types"]
    assert verdict is Verdict.NOT_SET_UP
    assert "use-ignore-files = false" in evidence


# --- outcome contracts (mission blueprint-multi-stack-contracts, task 3): judged by what the gate does, not which tool ---


def test_a_floor_enforced_by_pytest_cov_from_config_counts(repo: Repo) -> None:
    # The floor sits in pyproject and pytest-cov enforces it: no coverage.py command, no `--cov-fail-under` flag.
    _gate_with_cov(repo, "pytest --cov", pyproject=_PYPROJECT + "\n[tool.coverage.report]\nfail_under = 90\n")
    assert _rows(repo)["stack.python-uv.coverage"][0] is Verdict.PASSING


def test_a_floor_script_beside_a_committed_floor_file_counts(repo: Repo) -> None:
    _gate_with_cov(repo, "pytest --cov && python tools/check_coverage.py coverage.xml coverage-floor.json")
    repo.write("coverage-floor.json", '{"line": 90}')
    assert _rows(repo)["stack.python-uv.coverage"][0] is Verdict.PASSING


def test_measuring_without_any_floor_fails_the_coverage_outcome(repo: Repo) -> None:
    _gate_with_cov(repo, "pytest --cov")
    verdict, evidence, _ = _rows(repo)["stack.python-uv.coverage"]
    assert verdict is Verdict.FAILING
    assert "floor" in evidence


def _gate_with_tests(repo: Repo, recipe: str) -> None:
    _python_repo(repo)
    # pytest-timeout and `timeout =` are part of the tests role: a hung test must fail, not hang the gate.
    repo.write(
        "pyproject.toml",
        _PYPROJECT
        + "\n# pytest-timeout\n[tool.pytest.ini_options]\naddopts = '-q --strict-markers'\ntimeout = 900\nfilterwarnings = ['error']\n",
    )
    repo.write("justfile", f"check: lint t\n{_MAKEFILE.split(chr(10), 1)[1]}t:\n\t{recipe}\n")


@pytest.mark.parametrize(
    "recipe",
    [
        "uv run pytest",
        "uv run python -m gate_runner test -- uv run python -m gate_runner_python run",
        "uv run python -m gate_runner_python run",
        "uv run blueprint gate test",
        "uv run python -m blueprint gate test",
    ],
)
def test_tests_pass_when_the_gate_reaches_any_test_runner(repo: Repo, recipe: str) -> None:
    _gate_with_tests(repo, recipe)
    assert _rows(repo)["stack.python-uv.tests"][0] is Verdict.PASSING


def test_tests_are_not_set_up_without_strict_markers(repo: Repo) -> None:
    missing = "strict-markers"
    _gate_with_tests(repo, "uv run pytest")
    pyproject = (repo.root / "pyproject.toml").read_text(encoding="utf-8")
    repo.write("pyproject.toml", pyproject.replace(missing, "gone"))
    verdict, evidence, _ = _rows(repo)["stack.python-uv.tests"]
    assert verdict is Verdict.NOT_SET_UP
    assert missing in evidence


def test_tests_are_not_set_up_without_filterwarnings(repo: Repo) -> None:
    _gate_with_tests(repo, "uv run pytest")
    pyproject = (repo.root / "pyproject.toml").read_text(encoding="utf-8")
    repo.write("pyproject.toml", pyproject.replace("filterwarnings", "gone"))
    verdict, evidence, _ = _rows(repo)["stack.python-uv.tests"]
    assert verdict is Verdict.NOT_SET_UP
    assert "filterwarnings" in evidence


@pytest.mark.parametrize("missing", ["S", "C90"])
def test_the_linter_is_not_set_up_without_bandit_and_complexity_rules(repo: Repo, missing: str) -> None:
    _python_repo(repo)
    named = '["ALL"]'
    pyproject = (repo.root / "pyproject.toml").read_text(encoding="utf-8")
    repo.write("pyproject.toml", pyproject.replace(named, '["E", "F"]'))
    verdict, evidence, _ = _rows(repo)["stack.python-uv.linter"]
    assert verdict is Verdict.NOT_SET_UP
    assert f'"{missing}"' in evidence or "ALL" in evidence


def test_the_linter_passes_with_the_two_named_instead_of_all(repo: Repo) -> None:
    _python_repo(repo)
    pyproject = (repo.root / "pyproject.toml").read_text(encoding="utf-8")
    repo.write("pyproject.toml", pyproject.replace('["ALL"]', '["E", "S", "C90"]'))
    assert _rows(repo)["stack.python-uv.linter"][0] is Verdict.PASSING


def test_tests_fail_when_the_gate_reaches_no_test_runner(repo: Repo) -> None:
    _gate_with_tests(repo, "true")
    verdict, evidence, _ = _rows(repo)["stack.python-uv.tests"]
    assert verdict is Verdict.FAILING
    assert "runner" in evidence


@pytest.mark.parametrize(
    ("line", "verdict"),
    [
        ("uv run ruff check .", Verdict.PASSING),
        ("# uv run ruff check .", Verdict.FAILING),
        ('echo "uv run ruff check ."', Verdict.FAILING),
        ("echo uv run ruff check .", Verdict.FAILING),
        ("printf 'ruff check .\\n'", Verdict.FAILING),
        ('echo "linting" && uv run ruff check .', Verdict.PASSING),
        ('echo "linting"; uv run ruff check .', Verdict.PASSING),
    ],
)
def test_a_comment_or_a_message_naming_a_tool_does_not_run_it(repo: Repo, line: str, verdict: Verdict) -> None:
    # A recipe that only talks about `ruff check` ran nothing: it must not satisfy the linter row.
    _python_repo(repo)
    repo.write("justfile", "")
    repo.write("justfile", f"check:\n    {line}\n    true\n")
    assert _rows(repo)["stack.python-uv.linter"][0] is verdict


@pytest.mark.parametrize(
    "line", ['echo "docker build -f Dockerfile ."', "# docker build -f Dockerfile .", "echo docker build -f Dockerfile ."]
)
def test_a_message_naming_a_docker_build_is_not_a_build(repo: Repo, line: str) -> None:
    repo.write("Dockerfile", "FROM scratch\n")
    repo.write("justfile", f"check:\n    {line}\n")
    assert _rows(repo)["stack.dockerfile.tests"][0] is not Verdict.PASSING


def test_tests_are_not_set_up_without_a_timeout(repo: Repo) -> None:
    _gate_with_tests(repo, "uv run pytest")
    repo.write("pyproject.toml", _PYPROJECT + "\n[tool.pytest.ini_options]\naddopts = '-q'\n")
    verdict, evidence, _ = _rows(repo)["stack.python-uv.tests"]
    assert verdict is Verdict.NOT_SET_UP
    assert "timeout" in evidence


def test_go_and_rust_manifests_are_found_and_reported_unjudged(repo: Repo) -> None:
    # 0.18 dropped the go and rust profiles, not their detection: no profile means "unjudged", never silence.
    repo.write("go.mod", "module x\n")
    repo.write("Cargo.toml", "[package]\n")
    assert set(detect_stacks(repo.root)) == {"go", "rust"}
    rows = _rows(repo)
    assert rows["stack.go.profile"][0] is Verdict.FAILING
    assert "unjudged" in rows["stack.go.profile"][1]
    assert rows["stack.rust.profile"][0] is Verdict.FAILING


def _lint_config(repo: Repo, table: str) -> None:
    _python_repo(repo)
    repo.write("pyproject.toml", f'[project]\nname = "x"\nrequires-python = ">=3.12"\n\n[tool.ruff.lint]\n{table}\n')


@pytest.mark.parametrize(
    "table",
    [
        'select = ["ALL"]\nignore = ["S"]',
        'select = ["ALL"]\nignore = ["ALL"]',
        'select = ["E", "C90"]',  # no security rules
        'select = ["S"]',  # no complexity rule
        'select = ["S", "C90"]\nignore = ["C90"]',
        'select = ["S", "C90"]\nignore = ["C901"]',
        'select = ["ALL"]\n# select = ["S", "C90"] only as a comment\nignore = ["S"]',
    ],
)
def test_the_linter_row_reads_the_rule_set_not_the_text(repo: Repo, table: str) -> None:
    _lint_config(repo, table)
    assert _rows(repo)["stack.python-uv.linter"][0] is Verdict.NOT_SET_UP


@pytest.mark.parametrize(
    "table",
    ['select = ["ALL"]', 'select = ["ALL"]\nignore = ["S101", "D"]', 'select = ["E"]\nextend-select = ["S", "C90"]', 'select = ["S", "C"]'],
)
def test_the_linter_row_accepts_a_rule_set_that_holds_security_and_complexity(repo: Repo, table: str) -> None:
    _lint_config(repo, table)
    assert _rows(repo)["stack.python-uv.linter"][0] is Verdict.PASSING


def test_an_sdk_line_with_unicode_digits_is_no_installed_sdk(repo: Repo) -> None:
    _dotnet_repo(repo)
    _two_installs(repo, on_path="10.0.301", elsewhere="\uff11\uff10.0.301")
    verdict, evidence, _ = _rows(repo)["stack.dotnet.toolchain"]
    assert verdict is Verdict.FAILING
    assert "SDKs none" in evidence


def test_a_global_json_pin_with_a_label_is_still_judged_in_full(repo: Repo) -> None:
    _dotnet_repo(repo)
    repo.write("global.json", '{"sdk": {"version": "10.0.301-preview.1", "rollForward": "latestPatch"}}')
    _two_installs(repo, on_path="10.0.301", elsewhere="10.0.401")
    assert _rows(repo)["stack.dotnet.toolchain"][0] is Verdict.FAILING
