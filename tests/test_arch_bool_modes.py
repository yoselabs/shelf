"""No optionality (Article III): a bool parameter with a default is a mode, and each one is a named, justified row.

ruff FBT covers positional bools only. This check covers every function and method in `packages/*/src`
that takes a parameter annotated `bool`, `bool | None` or `Optional[bool]` WITH a default, keyword-only
included, private helpers included. A hit is keyed `package:function:parameter`, so one flag repeated on
a Protocol, its real and fake implementations is one row. The rows below are the CURRENT hits, triaged in docs/bool-modes-triage.md;
a new bool mode fails the gate,
a row whose flag is gone must be deleted. Reason prefixes:

- `split:` the flag picks between two behaviours of one operation; the reason names the separate type or function
- `fact:` the flag is data about one call, one value or one error (or a third-party library's own option), not a code path
- `cost:` the default is the complete or durable answer and the flag skips or adds a named cost (Article IX); ADR 0030
- `construction:` chosen once when the object is built, never per call; ADR 0030

Tolerance is a handler, not a flag (Article III, ADR 0030): a second check below covers public parameters named
force, overwrite, missing_ok, exist_ok, ignore_errors or check, and public parameters annotated Literal or an Enum
(the same flag in a coat). Each hit needs a row in `_POLICY_ALLOWED` with a reason.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

from any_arch import Hit, Rule, Source, check, plant, rows

_ROOT = Path(__file__).resolve().parent.parent


def _is_bool(annotation: ast.expr | None) -> bool:
    return annotation is not None and ast.unparse(annotation) in {"bool", "bool | None", "None | bool", "Optional[bool]"}


def _bool_modes(source: Source) -> Iterator[Hit]:
    """`package:function:parameter` for every parameter annotated bool with a default."""
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        args = node.args
        positional = [*args.posonlyargs, *args.args]
        defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
        for arg, default in [*zip(positional, defaults, strict=True), *zip(args.kwonlyargs, args.kw_defaults, strict=True)]:
            if default is not None and _is_bool(arg.annotation):
                yield f"{source.package}:{node.name}:{arg.arg}", node.lineno


_ALLOWED = {
    **rows(
        "fact: a verb opts out of the revision ETag (`read(cache=False)`): data stamped on the verb and read as a tag, no code path "
        "switches on it",
        "verbs:read:cache",
        "verbs:_verb:cache",
    ),
    **rows(
        "fact: the API mounts only the reads (`read_only=True`) or both reads and writes: a filter over the one registry's tags",
        "verbs:api:read_only",
        "verbs:api_server:read_only",
    ),
    **rows(
        "fact: the CLI's --full switch, passed through: the census run over every covered line, a mode the owner names on the command line",
        "mutation-prune:prune:full",
    ),
    **rows(
        "split: refuse and report a held lock whose recorded holder is dead, or replace its lock file and take it; "
        "a destructive step the caller opts into per acquire, the default never breaks (process-lock 0.5.0; a separate "
        "function would double the two acquire entry points)",
        "process-lock:acquire:break_stale",
        "process-lock:acquire_exclusive:break_stale",
    ),
    **rows(
        "split: create parent folders before locking, or require existing folders and raise FileNotFoundError; "
        "create_parent=True by default keeps consumers that rely on directory creation while ogy "
        "can refuse it for a dangling Git directory (process-lock 0.7.0); separate functions would double both acquire entry points",
        "process-lock:acquire:create_parent",
        "process-lock:acquire_exclusive:create_parent",
    ),
    **rows(
        "fact: Git's --directory request determines whether trailing-slash listing records are tree ancestors; "
        "the parser records the command's output format, keeping one shared validator",
        "git-porcelain:parse_ls_files:directory",
    ),
    # --- cost opt-ins and construction config (ADR 0030) ---
    **rows(
        "cost: durability tier of one write (fsync or not); the default is the safe one, off is for caches and hot state; ADR 0030",
        "any-json-doc:__init__:fsync",
        "atomic-io:atomic_write_bytes:fsync",
        "atomic-io:atomic_write_json:fsync",
        "atomic-io:atomic_write_text:fsync",
        "atomic-io:atomic_write_stream:fsync",
        "atomic-io:atomic_replace_bytes:fsync",
        "atomic-io:atomic_replace_json:fsync",
        "atomic-io:atomic_replace_text:fsync",
    ),
    **rows(
        "cost: the dirty flag needs one `git status` per worktree (Article IX: cost makes it opt-in); ADR 0030",
        "git-porcelain:worktrees:with_dirty",
    ),
    **rows(
        "cost: the network ls-remote probe; check_push=False stays local and fast; ADR 0030",
        "git-porcelain:readiness:check_push",
    ),
    **rows(
        "construction: whether a repo observation is cached, chosen once at construction, for fresh reads; ADR 0030",
        "git-porcelain:__init__:memoize",
    ),
    **rows(
        "cost: pin=False skips the checkout's environment pin for one call (the runner's own escape hatch); ADR 0030",
        "git-porcelain:run:pin",
        "git-porcelain:try_run:pin",
    ),
    # --- splits: the flag adds a second operation, which also exists on its own ---
    **rows(
        "split: bump=True is enqueue plus the separate Work.bump(keys) on the keys that already existed; a feeder gets one call "
        "and one Enqueued as evidence, any other caller uses bump() alone",
        "any-work:enqueue:bump",
    ),
    # --- facts: data about one call, value or error ---
    **rows(
        "fact: the include/skip choice is trafilatura's own extraction option, passed through; the page "
        "decides which regions are boilerplate",
        "content-extract:_extract_sync:include_comments",
        "content-extract:_extract_sync:include_links",
        "content-extract:_extract_sync:include_tables",
        "content-extract:extract_markdown:include_comments",
        "content-extract:extract_markdown:include_links",
        "content-extract:extract_markdown:include_tables",
        "convert-md:_extract_trafilatura:include_comments",
        "convert-md:_extract_trafilatura:include_links",
        "convert-md:_extract_trafilatura:include_tables",
        "convert-md:convert_html:include_comments",
        "convert-md:convert_html:include_links",
        "convert-md:convert_html:include_tables",
    ),
    **rows(
        "fact: a plist value written verbatim (RunAtLoad, KeepAlive); the function renders data, it does not branch on it",
        "launchd-agent:render_plist:keep_alive",
        "launchd-agent:render_plist:run_at_load",
    ),
    **rows(
        "fact: a query predicate on one `bd list` call (mirrors bd's own --all)",
        "beads-client:find:include_closed",
    ),
    **rows(
        "fact: a flag the user types on the command line (the repo scope, the output format), not a code path",
        "task-spec:lint:all_repos",
        "task-spec:lint:json_",
        "task-spec:queue:all_repos",
        "task-spec:queue:json_",
    ),
    **rows(
        "fact: json.dumps's own formatting option, passed through (like indent)",
        "atomic-io:atomic_write_json:sort_keys",
        "atomic-io:atomic_replace_json:sort_keys",
    ),
    **rows(
        "fact: the connection's thread affinity, passed to sqlite3 as check_same_thread",
        "sqlite-store:_open:shared",
    ),
    **rows(
        "fact: a field of the StopReport being built (the observation failed), not a code path",
        "stream-proc:report:error",
    ),
    **rows(
        "fact: subprocess's own start_new_session, passed to Popen; no caller varies it",
        "stream-proc:popen_registered:start_new_session",
    ),
    **rows(
        "fact: a property of the checkpoint (slow, or reads outside the repo), stored on Check, not a branch in the function",
        "blueprint:check:audit_only",
        "blueprint:check_each:audit_only",
    ),
    **rows(
        "fact: a Finding field: the blueprint itself cannot judge the row yet",
        "blueprint:not_checked:blueprint_gap",
    ),
    **rows(
        "fact: the model's load-time hardware and network placement, passed to llama.cpp (n_gpu_layers) "
        "and transformers (local_files_only)",
        "anyembed:__init__:gpu",
        "anyembed:__init__:offline",
    ),
    **rows(
        "fact: a request parameter of the completion call, like temperature, forwarded to the backend",
        "any-llm:complete:thinking_disabled",
    ),
    **rows(
        "fact: git's own tri-state option (None defers to git config), passed through",
        "git-porcelain:rebase:update_refs",
        "git-porcelain:rebase_onto:update_refs",
        "git-porcelain:start_rebase:update_refs",
    ),
    **rows(
        "fact: how much of the child's output the message quotes (the tail or all of it); the failure is the same",
        "git-porcelain:unavailable:full_output",
    ),
    **rows(
        "fact: whether the failure may be retried is data on the error, not a behaviour switch",
        "a2effect:__init__:retryable",
        "a2effect:register_error_kind:retryable",
        "any-llm:__init__:retryable",
        "git-porcelain:__init__:retryable",
        "git-porcelain:failure:retryable",
    ),
    **rows(
        "fact: an observed outcome passed into a pure classifier",
        "any-agent:classify:timed_out",
        "any-agent:classify:work_seen",
        "any-agent:finish:killed",
    ),
    **rows(
        "fact: a test-support opt-in; contract_tests and the pytest-shaped monkeypatch wrappers mirror pytest's own signature",
        "a2effect:__init_subclass__:abstract",
        "a2effect:contract_tests:dead_enricher",
        "a2effect:contract_tests:envelope_round_trip",
        "a2effect:contract_tests:surface_parity",
        "any-llm:delenv:raising",
        "any-llm:setattr:raising",
        "git-porcelain:delenv:raising",
    ),
}


_NAMED = frozenset({"force", "overwrite", "missing_ok", "exist_ok", "ignore_errors", "check"})
_ENUM_BASES = frozenset({"Enum", "StrEnum", "IntEnum", "Flag", "IntFlag"})


def _enums_and_aliases(tree: ast.Module) -> set[str]:
    """Names in one module that stand for a Literal or an Enum: Enum subclasses and `X = Literal[...]` aliases."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(ast.unparse(base).split(".")[-1] in _ENUM_BASES for base in node.bases):
            names.add(node.name)
        elif isinstance(node, ast.Assign | ast.AnnAssign | ast.TypeAlias):
            value = node.value
            target = node.name if isinstance(node, ast.TypeAlias) else (node.targets[0] if isinstance(node, ast.Assign) else node.target)
            if value is not None and "Literal[" in ast.unparse(value) and isinstance(target, ast.Name):
                names.add(target.id)
    return names


def _policy_params(source: Source) -> Iterator[Hit]:
    """`package:function:parameter` for each public function parameter that is a tolerance or policy switch."""
    coats = _enums_and_aliases(source.tree)
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) or (node.name.startswith("_") and node.name != "__init__"):
            continue
        for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
            note = ast.unparse(arg.annotation) if arg.annotation is not None else ""
            names = {n.id for n in ast.walk(arg.annotation) if isinstance(n, ast.Name)} if arg.annotation is not None else set()
            if arg.arg in _NAMED or "Literal[" in note or names & coats:
                yield f"{source.package}:{node.name}:{arg.arg}", node.lineno


_POLICY_ALLOWED = {
    **rows(
        "fact: which part of the checkout one `record` stages is a selection of data, not a second behaviour",
        "git-porcelain:record:paths",
        "git-porcelain:record_with_hooks:paths",
        "git-porcelain:record_stage:paths",
    ),
    **rows(
        "fact: git reset's own --soft/--mixed/--hard, passed through; it names git's three reset depths",
        "git-porcelain:reset:mode",
    ),
    **rows(
        "fact: a Literal CLI positional naming the verb's mode or the template kind, not a switch inside a function",
        "task-spec:lint:mode",
        "task-spec:template:kind",
    ),
    **rows(
        "fact: a one-member Literal naming the single setup target, a CLI positional, not a switch",
        "any-stt:setup:what",
    ),
    **rows(
        "fact: a tag naming the kind or outcome of one value or error; no code path branches on a caller's choice",
        "a2effect:register_error_kind:base",
        "any-agent:end:status",
        "beads-client:__init__:kind",
        "blueprint:failing:fixed_by",
        "blueprint:not_checked:fixed_by",
        "blueprint:not_set_up:fixed_by",
        "git-porcelain:__init__:reason",
        "llm-wobble:emit_wobble:tolerance",
        "task-spec:resolve:kind",
    ),
    **rows(
        "fact: a lookup key or backend setting forwarded as data (which model, store, directory kind or request level)",
        "any-stt:__init__:model_version",
        "any-stt:default_card:role",
        "anyembed:__init__:pooling",
        "any-llm:complete:effort",
        "app-dirs:plugin_dir:kind",
        "browser-cookies:read_cookies:source",
        "convert-md:convert_html:source_kind",
        "http-fetch:__init__:opener",
    ),
}


_KINDS = ("split", "fact", "cost", "construction")

BOOL_MODES = Rule(
    "bool-modes",
    "a bool parameter with a default is a mode (Article III: no optionality; split the behaviour or list it with a reason)",
    _bool_modes,
    _ALLOWED,
    _KINDS,
)
POLICY_PARAMS = Rule(
    "policy-params",
    "public parameter named force/overwrite/missing_ok/exist_ok/ignore_errors/check, or a Literal/Enum policy switch: "
    "raise a typed exception the caller catches, or make two verbs (Article III, ADR 0030)",
    _policy_params,
    _POLICY_ALLOWED,
    _KINDS,
)


def _count(tmp_path: Path, rule: Rule, source: str) -> dict[str, int]:
    return {key: len(lines) for key, lines in plant(rule, tmp_path, source).items()}


def test_repo_has_no_unlisted_bool_mode_and_every_row_is_live_and_reasoned() -> None:
    check(BOOL_MODES, _ROOT)


def test_planted_keyword_only_bool_is_found(tmp_path: Path) -> None:
    assert _count(tmp_path, BOOL_MODES, "def run(cmd, *, fast: bool = False): ...\n") == {"pkg:run:fast": 1}


def test_planted_positional_bool_with_default_and_tri_state_are_found(tmp_path: Path) -> None:
    source = "class C:\n    def go(self, a: int, flag: bool = True, maybe: bool | None = None): ...\n"
    assert _count(tmp_path, BOOL_MODES, source) == {"pkg:go:flag": 1, "pkg:go:maybe": 1}


def test_required_bool_and_non_bool_defaults_pass(tmp_path: Path) -> None:
    source = "def a(*, flag: bool): ...\ndef b(n: int = 0, s: str = 'x', f=False): ...\n"
    assert _count(tmp_path, BOOL_MODES, source) == {}


def test_repo_has_no_unlisted_policy_parameter_and_every_row_is_live_and_reasoned() -> None:
    check(POLICY_PARAMS, _ROOT)


def test_planted_tolerance_names_are_found_with_any_annotation(tmp_path: Path) -> None:
    source = "def drop(path, *, missing_ok): ...\ndef put(path, overwrite=False, force: bool = True, check=None): ...\n"
    assert _count(tmp_path, POLICY_PARAMS, source) == {
        "pkg:drop:missing_ok": 1,
        "pkg:put:overwrite": 1,
        "pkg:put:force": 1,
        "pkg:put:check": 1,
    }


def test_planted_literal_enum_and_alias_policy_are_found(tmp_path: Path) -> None:
    source = (
        "from enum import Enum\nfrom typing import Literal, Annotated\n"
        "class Mode(Enum):\n    A = 1\n"
        "Policy = Literal['a', 'b']\n"
        "def a(x: Literal['p', 'q']): ...\n"
        "def b(x: Mode | None = None): ...\n"
        "def c(x: Policy): ...\n"
        "def d(x: Annotated[Literal['p'], 1]): ...\n"
    )
    assert _count(tmp_path, POLICY_PARAMS, source) == {"pkg:a:x": 1, "pkg:b:x": 1, "pkg:c:x": 1, "pkg:d:x": 1}


def test_private_functions_and_plain_parameters_pass(tmp_path: Path) -> None:
    source = "def _hidden(force: bool): ...\ndef shown(path: str, limit: int = 3, mode_name: str = 'x'): ...\n"
    assert _count(tmp_path, POLICY_PARAMS, source) == {}
