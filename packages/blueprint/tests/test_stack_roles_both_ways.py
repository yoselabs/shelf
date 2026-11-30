"""dotnet, nix, shell, dockerfile and compose: each role passes on a repo set up the profile's way and not on one without it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.testing import Repo

_NOT_PASSING = {Verdict.FAILING, Verdict.NOT_SET_UP}
_NOTHING_RUNS = "check:\n\ttrue\n"
_TYPOS = {"typos.toml": "[default]\n"}


def _rows(repo: Repo, stack: str) -> dict[str, Verdict]:
    repo.commit()
    rows = run(repo.root, concern="stack", env=repo.env).rows
    return {r.id: r.verdict for r in rows if r.id.startswith(f"stack.{stack}.")}


def _gate(*steps: str) -> str:
    return "check:\n" + "".join(f"\t{step}\n" for step in steps)


def _passes(repo: Repo, stack: str, roles: tuple[str, ...]) -> None:
    rows = _rows(repo, stack)
    assert {role: rows[f"stack.{stack}.{role}"] for role in roles} == dict.fromkeys(roles, Verdict.PASSING)


def _stops_passing(repo: Repo, stack: str, role: str, break_it: Callable[[Repo], None]) -> None:
    break_it(repo)
    assert _rows(repo, stack)[f"stack.{stack}.{role}"] in _NOT_PASSING


# --- dotnet ---------------------------------------------------------------------------------------------------------------

_DOTNET_PROPS = "\n".join(  # noqa: FLY002
    [
        "<TreatWarningsAsErrors>true",
        "<AnalysisLevel>latest-all",
        "<EnforceCodeStyleInBuild>true",
        "Meziantou.Analyzer",
        "Roslynator.Analyzers",
        "SonarAnalyzer.CSharp",
        "Microsoft.VisualStudio.Threading.Analyzers",
        "IDisposableAnalyzers",
        "ErrorProne.NET.CoreAnalyzers",
        "SharpSource",
        "Nullable.Extended.Analyzer",
        "ReflectionAnalyzers",
        "<Nullable>enable",
        "nullable",
        "BannedApiAnalyzers",
        "NsDepCop",
        "AllowedRefs",
        "ManagePackageVersionsCentrally",
        "CentralPackageTransitivePinningEnabled",
        "NuGetAuditMode",
        "",
    ]
)
_DOTNET_EDITORCONFIG = "dotnet_analyzer_diagnostic.severity = warning\ncategory-Style.severity = none\nIDE0010\n"
_DOTNET_FILES = {
    "src/App/App.csproj": '<Project Sdk="Microsoft.NET.Sdk"></Project>\n',
    "Directory.Build.props": _DOTNET_PROPS,
    ".editorconfig": _DOTNET_EDITORCONFIG,
    "Directory.Packages.props": "TngTech.ArchUnitNET\n",
    ".config/dotnet-tools.json": '{"tools": {"csharpier": {}}}\n',
    "global.json": '{"sdk": {"version": "10.0.100", "rollForward": "latestPatch"}, "test": {"runner": "Microsoft.Testing.Platform"}}\n',
    "BannedSymbols.txt": "",
    "src/App/config.nsdepcop": "",
    ".pre-commit-config.yaml": "dotnet csharpier check\ntypos\n",
    **_TYPOS,
}
_DOTNET_STEPS = ("dotnet csharpier check .", "dotnet build", "dotnet test", "typos")
_DOTNET_ROLES = ("formatter", "linter", "types", "dependencies", "tests", "spelling", "architecture", "hooks")


def _dotnet(repo: Repo) -> None:
    for rel, text in _DOTNET_FILES.items():
        repo.write(rel, text)
    repo.write("justfile", _gate(*_DOTNET_STEPS))


def test_a_dotnet_repo_set_up_the_profiles_way_passes_its_roles(repo: Repo) -> None:
    _dotnet(repo)
    _passes(repo, "dotnet", _DOTNET_ROLES)


@pytest.mark.parametrize(
    ("role", "break_it"),
    [
        ("formatter", lambda r: r.write(".config/dotnet-tools.json", "{}\n")),
        ("linter", lambda r: r.write("Directory.Build.props", "<Project/>\n")),
        ("types", lambda r: r.write("Directory.Build.props", "<Project/>\n")),
        ("dependencies", lambda r: r.write("Directory.Build.props", "<Project/>\n")),
        ("tests", lambda r: r.write("global.json", '{"sdk": {"version": "10.0.100", "rollForward": "latestPatch"}}\n')),
        ("spelling", lambda r: r.write("justfile", _gate(*_DOTNET_STEPS[:3]))),
        ("architecture", lambda r: r.write("Directory.Build.props", "<Project/>\n")),
        ("hooks", lambda r: r.write(".pre-commit-config.yaml", "other\n")),
    ],
)
def test_each_dotnet_role_stops_passing_when_its_setup_is_taken_away(repo: Repo, role: str, break_it: Callable[[Repo], None]) -> None:
    _dotnet(repo)
    _stops_passing(repo, "dotnet", role, break_it)


# --- nix ------------------------------------------------------------------------------------------------------------------

_NIX_FILES = {
    "hosts/bee/flake.nix": '{ inputs.a.inputs.nixpkgs.follows = "nixpkgs"; }\n',
    ".pre-commit-config.yaml": "nixfmt\ndeadnix\n",
    **_TYPOS,
}
_NIX_STEPS = ("nixfmt --check .", "deadnix --fail .", "statix check .", "typos")
_NIX_ROLES = ("formatter", "linter", "dependencies", "spelling", "hooks")


def _nix(repo: Repo) -> None:
    for rel, text in _NIX_FILES.items():
        repo.write(rel, text)
    repo.write("justfile", _gate(*_NIX_STEPS))


def test_a_nix_repo_set_up_the_profiles_way_passes_its_roles(repo: Repo) -> None:
    _nix(repo)
    _passes(repo, "nix", _NIX_ROLES)


@pytest.mark.parametrize(
    ("role", "break_it"),
    [
        ("formatter", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("linter", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("dependencies", lambda r: r.write("hosts/bee/flake.nix", "{ }\n")),
        ("spelling", lambda r: r.write("justfile", _gate(*_NIX_STEPS[:3]))),
        ("hooks", lambda r: r.write(".pre-commit-config.yaml", "other\n")),
    ],
)
def test_each_nix_role_stops_passing_when_its_setup_is_taken_away(repo: Repo, role: str, break_it: Callable[[Repo], None]) -> None:
    _nix(repo)
    _stops_passing(repo, "nix", role, break_it)


# --- shell ----------------------------------------------------------------------------------------------------------------

_SHELL_STEPS = ("shfmt -d .", "shellcheck tools/a.sh tools/b.sh")
_SHELL_ROLES = ("formatter", "linter", "hooks")


def _shell(repo: Repo) -> None:
    for name in ("a", "b"):
        repo.write_executable(f"tools/{name}.sh", "#!/usr/bin/env bash\nset -euo pipefail\necho hi\n")
    repo.write(".editorconfig", "[*.sh]\nindent_style = space\n")
    repo.write("mise.toml", '[tools]\nshfmt = "3.12.0"\n')
    repo.write(".pre-commit-config.yaml", "shellcheck\n")
    repo.write("justfile", _gate(*_SHELL_STEPS))


def test_a_shell_repo_set_up_the_profiles_way_passes_its_roles(repo: Repo) -> None:
    _shell(repo)
    _passes(repo, "shell", _SHELL_ROLES)


@pytest.mark.parametrize(
    ("role", "break_it"),
    [
        ("formatter", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("linter", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("hooks", lambda r: r.write(".pre-commit-config.yaml", "other\n")),
    ],
)
def test_each_shell_role_stops_passing_when_its_setup_is_taken_away(repo: Repo, role: str, break_it: Callable[[Repo], None]) -> None:
    _shell(repo)
    _stops_passing(repo, "shell", role, break_it)


# --- dockerfile and compose hooks -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stack", "files", "hook"),
    [
        ("dockerfile", {"Dockerfile": "FROM python:3.12-slim\n"}, "hadolint"),
        ("compose", {"compose.yml": "services:\n  db:\n    image: postgres:17\n"}, "dclint"),
    ],
)
def test_the_image_stacks_hook_role_passes_with_its_hook_and_not_without(repo: Repo, stack: str, files: dict[str, str], hook: str) -> None:
    for rel, text in files.items():
        repo.write(rel, text)
    repo.write(".pre-commit-config.yaml", f"{hook}\n")
    _passes(repo, stack, ("hooks",))
    repo.write(".pre-commit-config.yaml", "other\n")
    assert _rows(repo, stack)[f"stack.{stack}.hooks"] in _NOT_PASSING
