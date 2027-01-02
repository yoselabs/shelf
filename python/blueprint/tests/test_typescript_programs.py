from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.stacks.node import typescript_programs
from blueprint.stacks.node.testing import node_workspace
from blueprint.stacks.node.tools.typescript_config import Programs

from blueprint import apply, escape_ledger, hidden_files

if TYPE_CHECKING:
    from blueprint.testing import Repo

_TODAY = date(2026, 12, 25)
_RULE = "typescript:unchecked"


@pytest.mark.parametrize("path", ["tsconfig.json", "frontend/e2e/tsconfig.json", "config/check.json"])
def test_explicit_config_paths_are_unchanged_even_when_missing(path: str) -> None:
    programs = Programs((), lambda _path: None, lambda _pattern, _name: False)
    assert programs.config_path(path) == path
    with pytest.raises(ValueError, match=f"^{path}: cannot read the checked TypeScript config$"):
        programs.checked(path, build=False, resolve=True)


def test_nested_type_program_selection_needs_no_redundant_roster(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("justfile", "check: types\n\ntypes:\n    cd frontend && pnpm exec tsc --noEmit\n")
    before = _missing(repo)
    assert "frontend/e2e/src/value.ts" in before
    assert "frontend/src/value.tsx" not in before
    repo.declare_module("frontend")
    repo.declare_module("frontend/e2e")
    assert _missing(repo) == before


def test_parent_floor_program_cannot_excuse_hidden_nested_sources(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("justfile", "check: types\n\ntypes:\n    cd frontend && blueprint gate folder-types --repo ..\n")
    assert "frontend/src/value.tsx" in typescript_programs.checked(repo.root)
    assert "frontend/e2e/src/value.ts" not in typescript_programs.checked(repo.root)


def _program(repo: Repo, config: dict[str, object], command: str = "pnpm exec tsc --noEmit") -> None:
    repo.write("tsconfig.json", json.dumps(config))
    repo.write("justfile", f"check: types\n\ntypes:\n    {command}\n")


def _missing(repo: Repo) -> set[str]:
    return {path for rule, path in escape_ledger.PROGRAMS.measure(repo.root, None) if rule == _RULE}


@pytest.mark.parametrize("suffix", ["ts", "tsx", "cts", "mts", "d.ts"])
@pytest.mark.parametrize("selection", [{"include": ["src"]}, {"files": []}, {"exclude": ["tools"]}])
def test_each_authored_file_outside_the_checked_program_is_named(repo: Repo, suffix: str, selection: dict[str, object]) -> None:
    _program(repo, selection)
    repo.write(f"tools/run.{suffix}", "export {};\n")
    assert _missing(repo) == {f"tools/run.{suffix}"}


@pytest.mark.parametrize("build", [False, True])
def test_references_are_checked_only_by_a_build_invocation(repo: Repo, *, build: bool) -> None:
    _program(repo, {"files": [], "references": [{"path": "app"}]}, "pnpm exec tsc " + ("-b" if build else "--noEmit"))
    repo.write("app/tsconfig.json", '{"include": ["src"]}')
    repo.write("app/src/main.ts", "export {};")
    assert _missing(repo) == (set() if build else {"app/src/main.ts"})


def test_extends_paths_keep_their_origin_and_files_bypass_exclude(repo: Repo) -> None:
    _program(repo, {"extends": "./config/base.json", "files": ["tools/kept.cts"], "exclude": ["tools"]})
    repo.write("config/base.json", '{"include": ["../src/**/*.ts"]}')
    repo.write("src/deep/main.ts", "export {};")
    repo.write("tools/kept.cts", "export {};")
    repo.write("tools/missed.mts", "export {};")
    assert _missing(repo) == {"tools/missed.mts"}


def test_imported_files_are_checked_even_when_excluded_from_roots(repo: Repo) -> None:
    _program(repo, {"files": ["src/main.ts"], "exclude": ["lib"]})
    repo.write("src/main.ts", 'import { value } from "../lib/value.js";\nexport { value };')
    repo.write("lib/value.ts", "export const value = 1;")
    assert _missing(repo) == set()


def test_an_import_through_inherited_paths_belongs_to_the_program(repo: Repo) -> None:
    _program(repo, {"extends": "./config/base.json", "files": ["src/main.ts"]})
    repo.write("config/base.json", '{"compilerOptions":{"baseUrl":"..","paths":{"@lib/*":["lib/*"]}}}')
    repo.write("src/main.ts", 'export { value } from "@lib/value";')
    repo.write("lib/value.ts", "export const value = 1;")
    assert _missing(repo) == set()


@pytest.mark.parametrize("target", ["", "src/main.ts"])
def test_no_resolve_on_the_gate_command_leaves_imported_files_unchecked(repo: Repo, target: str) -> None:
    _program(repo, {"include": ["src"]}, "pnpm exec tsc --noResolve " + target)
    repo.write("src/main.ts", 'export { value } from "../lib/value";')
    repo.write("lib/value.ts", "export const value = 1;")
    assert _missing(repo) == {"lib/value.ts"}


@pytest.mark.parametrize(("javascript", "typescript"), [("mjs", "mts"), ("cjs", "cts")])
def test_module_extension_substitution_checks_the_matching_typescript_file(repo: Repo, javascript: str, typescript: str) -> None:
    _program(repo, {"files": ["src/main.ts"]})
    repo.write("src/main.ts", f'export {{ value }} from "../lib/value.{javascript}";')
    repo.write(f"lib/value.{typescript}", "export const value = 1;")
    repo.write("lib/value.ts", "export const value = 2;")
    assert _missing(repo) == {"lib/value.ts"}


@pytest.mark.parametrize("text", ['// import "../lib/value";', "const example = 'import \"../lib/value\";';"])
def test_comments_and_string_examples_cannot_claim_import_coverage(repo: Repo, text: str) -> None:
    _program(repo, {"files": ["src/main.ts"]})
    repo.write("src/main.ts", text)
    repo.write("lib/value.ts", "export const value = 1;")
    assert _missing(repo) == {"lib/value.ts"}


@pytest.mark.parametrize("option", ["--noCheck", "--showConfig", "--listFilesOnly"])
def test_a_command_that_does_not_typecheck_cannot_claim_a_program(repo: Repo, option: str) -> None:
    _program(repo, {}, "pnpm exec tsc " + option)
    repo.write("src/main.ts", "export {};")
    assert _missing(repo) == {"src/main.ts"}


def test_a_confirmed_exact_approval_covers_only_its_file(repo: Repo) -> None:
    _program(repo, {"files": []})
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")
    repo.write("tools/approved.ts", "export {};")
    repo.write(
        ".config/blueprint.toml",
        '[[approval]]\nrule = "typescript:unchecked"\nfile = "tools/approved.ts"\ncount = 1\n'
        'reason = "owner choice"\ndecided_by = "owner"\nconfirmed_on = 2026-12-20\n',
    )
    assert not escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).problems
    repo.write("tools/new.ts", "export {};")
    assert escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).grown


@pytest.mark.parametrize("command", ["pnpm exec tsc -p config/check.json", "pnpm run types", "cd config && pnpm exec tsc"])
def test_only_the_program_selected_by_the_gate_counts(repo: Repo, command: str) -> None:
    _program(repo, {"include": ["ignored"]}, command)
    repo.write("package.json", '{"scripts":{"types":"tsc -p config/check.json"}}')
    repo.write("config/check.json", '{"include":["../src"]}')
    repo.write("config/tsconfig.json", '{"extends":"./check.json"}')
    repo.write("src/main.ts", "export {};")
    repo.write("ignored/missed.ts", "export {};")
    assert _missing(repo) == {"ignored/missed.ts"}


@pytest.mark.parametrize("command", ["echo tsc --noEmit", "true", "touch tsc", "pnpm run unrelated tsc", "true || pnpm exec tsc"])
def test_an_unused_typecheck_recipe_cannot_claim_coverage(repo: Repo, command: str) -> None:
    _program(repo, {}, command)
    repo.write("src/main.ts", "export {};")
    repo.write("extra.just", "unused:\n    pnpm exec tsc\n")
    assert _missing(repo) == {"src/main.ts"}


def test_skip_lib_check_is_preserved_and_samples_need_no_approval(repo: Repo) -> None:
    _program(repo, {"compilerOptions": {"skipLibCheck": True}, "include": ["src"]})
    repo.write("src/types.d.ts", "export interface Value {}")
    repo.write("tests/fixtures/input.mts", "broken sample")
    assert _missing(repo) == set()
    assert json.loads((repo.root / "tsconfig.json").read_text())["compilerOptions"]["skipLibCheck"] is True


@pytest.mark.parametrize("existing", ["absent", "base", "working"])
def test_apply_adopts_historical_gaps_once_and_refuses_new_ones(repo: Repo, existing: str) -> None:
    _program(repo, {"include": ["src"]})
    repo.write("tools/old.ts", "export {};")
    if existing == "base":
        repo.write(escape_ledger.PROGRAMS.record, "{}\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")
    if existing == "working":
        repo.write(escape_ledger.PROGRAMS.record, "{}\n")
    result = apply.apply(repo.root, "stack.inline-escapes", yes=True, env=repo.env)
    assert "tools/old.ts" in str(result)
    assert not escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).problems
    repo.write("tools/new.ts", "export {};")
    apply.apply(repo.root, "stack.inline-escapes", yes=True, env=repo.env)
    assert escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).grown


@pytest.mark.parametrize(
    ("filters", "missing"),
    [
        ("--filter backend --filter board-ui", set()),
        ("--filter=backend --filter=board-ui", set()),
        ("--filter backend", {"frontend/src/app.tsx"}),
        (
            "--filter '*'",
            {
                "backend/src/main.ts",
                "backend/test/wishes.test.ts",
                "backend/tools/openapi.ts",
                "backend/test/openapi.test.ts",
                "frontend/src/app.tsx",
            },
        ),
        ("--filter backend...", None),
        ("--filter '!backend'", None),
        ("--filter unknown", None),
        ("--filter backend --prod", None),
        ("--filter backend --filter unknown", None),
        ("--filter backend --recursive", None),
        ("--filter backend --dir frontend", None),
    ],
)
def test_consumer_filtered_gate_programs(repo: Repo, filters: str, missing: set[str] | None) -> None:
    sources = _consumer(repo, filters)
    expected = sources if missing is None else missing
    assert _missing(repo) == expected
    hiders = {h.subject for h in hidden_files.found(repo.root) if h.kind.startswith("tsconfig")}
    assert ("backend/*" in hiders) is any(p.startswith("backend/") for p in expected)
    assert ("frontend/*" in hiders) is any(p.startswith("frontend/") for p in expected)


@pytest.mark.parametrize(
    "workspace",
    [
        "packages:\n  - 'backend' # checked\n  - \"frontend\"\n  - '!frontend' # excluded\n",
        "packages: ['backend', \"frontend\", '!frontend'] # workspace packages\n",
    ],
)
def test_filtered_programs_resolve_workspace_list_forms(repo: Repo, workspace: str) -> None:
    _consumer(repo, "--filter backend")
    repo.write("pnpm-workspace.yaml", workspace)
    assert _missing(repo) == {"frontend/src/app.tsx"}


def _consumer(repo: Repo, filters: str) -> set[str]:
    repo.declare_module(".")
    repo.write("package.json", '{"name":"root"}')
    repo.write("pnpm-workspace.yaml", "packages:\n  - backend\n  - frontend\n")
    repo.write(
        "justfile",
        'set shell := ["bash", "-euo", "pipefail", "-c"]\nset allow-duplicate-recipes\n'
        'import ".config/blueprint/base.just"\n'
        'import ".config/blueprint/node.just"\nimport ".config/blueprint/steps.just"\n',
    )
    repo.write(
        ".config/blueprint/base.just",
        'check: (steps "ui-types" "step-types")\n\nsteps +names:\n    uv run --project checks python -m gate_runner steps {{ names }}\n',
    )
    repo.write(".config/blueprint/node.just", "ui-types:\n    uv run --project checks python -I -m blueprint gate folder-types --repo .\n")
    repo.write(".config/blueprint/steps.just", f"step-types:\n    pnpm {filters} exec tsc --noEmit\n")
    repo.write(
        ".config/blueprint/tsconfig.base.json",
        '{"compilerOptions":{"strict":true,"noUncheckedIndexedAccess":true,"exactOptionalPropertyTypes":true}}',
    )
    repo.write(
        "tsconfig.json",
        '{"extends":["./.config/blueprint/tsconfig.base.json","./backend/tsconfig.json"],'
        '"include":["*.config.ts","*/*.config.ts","frontend/e2e/*.config.ts","frontend/e2e/steps"]}',
    )
    for folder, name, include in [("backend", "backend", ["src", "test"]), ("frontend", "board-ui", ["src"])]:
        repo.write(folder + "/package.json", json.dumps({"name": name}))
        repo.write(folder + "/tsconfig.json", json.dumps({"extends": "../.config/blueprint/tsconfig.base.json", "include": include}))
    sources = {
        "backend/src/main.ts",
        "backend/test/wishes.test.ts",
        "backend/tools/openapi.ts",
        "backend/test/openapi.test.ts",
        "frontend/src/app.tsx",
    }
    for path in sources:
        repo.write(path, 'import "../tools/openapi.js";' if path.endswith("openapi.test.ts") else "export {};\n")
    return sources


@pytest.mark.parametrize("filters", ["--filter backend", "--filter backend --filter board-ui"])
def test_apply_removes_previously_frozen_checked_programs(repo: Repo, filters: str) -> None:
    sources = _consumer(repo, filters)
    record = escape_ledger.PROGRAMS.record
    repo.write(record, json.dumps({f"{_RULE} {p}": 1 for p in sources}))
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    before = (repo.root / record).read_text()
    assert escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).problems
    assert (repo.root / record).read_text() == before
    apply.apply(repo.root, "stack.inline-escapes", yes=True, env=repo.env)
    remaining = {f"{_RULE} {p}": 1 for p in _missing(repo)}
    assert json.loads((repo.root / record).read_text()) == remaining
    assert not escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).problems


def test_duplicate_workspace_names_cannot_claim_coverage(repo: Repo) -> None:
    sources = _consumer(repo, "--filter backend --filter board-ui")
    repo.write("frontend/package.json", '{"name":"backend"}')
    assert _missing(repo) == sources


def test_apply_program_cleanup_never_adds_new_unchecked_files(repo: Repo) -> None:
    sources = _consumer(repo, "--filter backend --filter board-ui")
    record = escape_ledger.PROGRAMS.record
    repo.write(record, json.dumps({f"{_RULE} {p}": 1 for p in sources}))
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write("frontend/tools/new.ts", "export {};\n")
    apply.apply(repo.root, "stack.inline-escapes", yes=True, env=repo.env)
    assert json.loads((repo.root / record).read_text()) == {}
    assert escape_ledger.judge(repo.root, _TODAY, escape_ledger.PROGRAMS).problems
