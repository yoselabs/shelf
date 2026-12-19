"""The gate as a graph of recipes, read from a justfile (the shelf's runner, ADR 0023).

A justfile is read through `just --dump --dump-format json`, so blueprint never parses just syntax itself:
recipes carry their dependencies (with arguments) and their body as fragments, with `{{var}}` left unexpanded.
A Makefile is not read (ADR 0023, ADR 0028: no backward compatibility); a repo with one and no justfile fails `gate.runner`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from blueprint import reads
from blueprint.model import as_list, as_tables, toml_table

if TYPE_CHECKING:
    from collections.abc import Iterator

    from blueprint.model import Context

JUSTFILES = ("justfile", "Justfile", ".justfile")
MAKEFILE = "Makefile"

# The oldest just the rendered gate runs on: modules (`folder::recipe`), `[script]`, `[arg]`.
MINIMUM_JUST = "1.58.0"
# `set minimum-version := '1.58.0'` at the start of a line (a commented one is not a declaration).
MINIMUM_VERSION = re.compile(r"^set\s+minimum-version\s*:=\s*['\"]([^'\"]+)['\"]", re.MULTILINE)

# `[script]` runs its body through this interpreter: bash with errexit, nounset and pipefail (what shebang recipes wrote by hand).
# A bare `[script('bash')]` names its own interpreter and drops the setting, so pipefail is off.
SCRIPT_INTERPRETER = "set script-interpreter := ['bash', '-euo', 'pipefail']"
SCRIPT_INTERPRETER_DECLARED = re.compile(r"^set\s+script-interpreter\s*:=", re.MULTILINE)
# A `#!` line of a bash, sh, dash or ksh recipe: the shells a bare `[script]` runs as bash (zsh and the rest are not converted).
SHELL_SHEBANG = re.compile(r"^#!.*\b(?:ba|da|k)?sh\b")

# A gate that runs the hook config (`pre-commit run --all-files`, `prek run`): every hook in it is part of the gate.
HOOK_RUN = re.compile(r"\b(?:pre-commit|prek)\s+(?:(?:-c|--config)[= ]\S+\s+)?run\b")
# `just container check`, `uv run just check`, `{{just_executable()}} test`: a body that runs another recipe.
_JUST_CALL = re.compile(r"\bjust\s+(?:--?[\w-]+(?:=\S+)?\s+)*([A-Za-z_][\w-]*)")


@dataclass(frozen=True)
class Parameter:
    """A recipe parameter as the dump gives it: `kind` is singular, plus or star; `pattern` is its `[arg(pattern=...)]`, if any."""

    name: str
    kind: str = "singular"
    pattern: str | None = None


@dataclass(frozen=True)
class Recipe:
    """One recipe: the recipes it names (dependencies and arguments), and its body text."""

    names: tuple[str, ...]
    body: str
    parameters: tuple[Parameter, ...] = ()
    # The body line by line, in order: ("text", s) is literal text, ("param", name) a `{{name}}` of a parameter,
    # ("safe", "") any other `{{ expression }}` (a `quote()` call: nothing a row can judge).
    lines: tuple[tuple[tuple[str, str], ...], ...] = ()
    # True when a shell runs the body (not a python/node shebang or `[script('python3')]`); `linewise` when each line is its own shell.
    shell: bool = True
    linewise: bool = True
    # Whether the body starts with a shebang line (`[script]` recipes read True too: the attribute tells them apart).
    shebang: bool = False
    # just's own JSON for the recipe's `[attributes]` (untyped).
    attributes: tuple[object, ...] = ()
    # The `# comment` above the recipe, as just reports it.
    doc: str = ""

    @property
    def patterns(self) -> dict[str, str]:
        """The parameters that carry an `[arg(pattern=...)]`, by name."""
        return {p.name: p.pattern for p in self.parameters if p.pattern}

    @property
    def script(self) -> object:
        """The `[script]` attribute's value (None for bare `[script]`, a dict for `[script('bash')]`), or `False` when there is none."""
        for attribute in self.attributes:
            if isinstance(attribute, dict) and "script" in attribute:
                return attribute["script"]
        return False

    @property
    def is_shebang(self) -> bool:
        """A recipe with a `#!` first line, not a `[script]` one."""
        return self.shebang and self.script is False


@dataclass(frozen=True)
class Gate:
    """The repo's gate: its justfile's path and text, and the recipes `check` can reach."""

    path: str
    text: str
    recipes: dict[str, Recipe] = field(default_factory=dict)
    # Why the graph is empty although the file exists: the runner is missing, or it rejected the file.
    unread: str = ""
    # The names handed to the `steps` recipe by `check`: the gate's steps, the ones gate-runner can skip.
    stepped: tuple[str, ...] = ()
    # The text of each `mod` module (its file and what it imports) by name, `outer::inner` when nested: a module has its own settings.
    modules: dict[str, str] = field(default_factory=dict)
    # Repo-relative path of each `mod` file, as the dump names it.
    module_files: tuple[str, ...] = ()

    def has_recipe(self, name: str) -> bool:
        return name in self.recipes if self.recipes else bool(re.search(rf"^{re.escape(name)}\s*:(?!=)", self.text, re.MULTILINE))

    def reachable(self, start: str = "check") -> list[str]:
        """Bodies of every recipe `start` reaches, in name order; the whole file when the runner could not read it."""
        if not self.recipes:
            return [self.text]
        seen, queue = {start}, [start]
        while queue:
            for nxt in sorted(set(self.recipes.get(queue.pop(), Recipe((), "")).names) & self.recipes.keys() - seen):
                seen.add(nxt)
                queue.append(nxt)
        return [self.recipes[name].body for name in sorted(seen) if name in self.recipes]

    def gate_recipes(self) -> str:
        """The body text of everything `check` or `check-all` reaches, joined.

        `check-all` counts: a repo may narrow `check` to what a change touches and keep the whole
        run (coverage floor included) in `check-all`, which is run before a release tag.
        """
        return executable("\n".join(dict.fromkeys(self.reachable("check") + self.reachable("check-all"))))


_PRINTS = frozenset({"echo", "printf"})
_CHAIN = re.compile(r"&&|\|\||;|\|")


def executable(text: str) -> str:
    """`text` without the lines that only talk about a command: comments, and `echo`/`printf` (a name in a message runs nothing)."""
    kept = []
    for line in text.splitlines():
        words = line.lstrip(" \t@-").split(None, 1)
        if words and words[0].startswith("#"):
            continue
        if words and words[0] in _PRINTS:
            # what the message says runs nothing; a command chained after it (`echo "lint" && ruff check`) still does
            kept.append("".join(_CHAIN.split(line, maxsplit=1)[1:]))
            continue
        kept.append(line)
    return "\n".join(kept)


def just_command(ctx: Context) -> str:
    """`just` from PATH, else the repo's pinned one (`uv add --dev rust-just` puts it in .venv/bin)."""
    pinned = ctx.path(".venv/bin/just")
    return "just" if ctx.has("just") or not pinned.is_file() else str(pinned)


def load(ctx: Context) -> Gate | None:
    """The repo's gate: its justfile, or None.

    Read once per run: a dozen checkpoints ask, and each ask used to run `just --dump` again (measured 2026-11-27).
    """
    reads.everything()  # the answer is kept for the next check: that one reads the justfile too
    if "gate" not in ctx.memo:
        ctx.memo["gate"] = _read_gate(ctx)
    gate = ctx.memo["gate"]
    return gate if isinstance(gate, Gate) or gate is None else None


def _read_gate(ctx: Context) -> Gate | None:
    for name in JUSTFILES:
        if (text := ctx.read(name)) is not None:
            return _just(ctx, name, _with_imports(ctx, text), _modules(ctx, name, text))
    return None


_IMPORT = re.compile(r"^import\??\s+['\"]([^'\"]+)['\"]", re.MULTILINE)


def _with_imports(ctx: Context, text: str) -> str:
    """The justfile's text followed by the text of each file it imports (just flattens them: `.config/blueprint/*.just`, ADR 0029)."""
    return "\n".join([text, *(part for path in _IMPORT.findall(text) if (part := ctx.read(path)) is not None)])


_MOD = re.compile(r"^mod\??\s+([\w-]+)(?:\s+['\"]([^'\"]+)['\"])?", re.MULTILINE)


def _modules(ctx: Context, path: str, text: str) -> dict[str, str]:
    """The text of each `mod` module declared in the justfile or a file it imports, with what the module file imports.

    A `mod` path is relative to the file that declares it; without one the module is `<name>.just` or `<name>/mod.just` beside it.
    """
    found: dict[str, str] = {}
    declaring = [(path, text), *((p, part) for p in _IMPORT.findall(text) if (part := ctx.read(p)) is not None)]
    for file, body in declaring:
        _module_texts(ctx, file, body, "", found)
    return found


def _module_texts(ctx: Context, file: str, body: str, prefix: str, found: dict[str, str]) -> None:
    here = PurePosixPath(file).parent
    for name, rel in _MOD.findall(body):
        candidates = [rel] if rel else [f"{name}.just", f"{name}/mod.just"]
        for candidate in candidates:
            module = os.path.normpath(str(here / candidate))
            if (module_text := ctx.read(module)) is not None:
                parts = [
                    module_text,
                    *(
                        p
                        for i in _IMPORT.findall(module_text)
                        if (p := ctx.read(os.path.normpath(str(PurePosixPath(module).parent / i)))) is not None
                    ),
                ]
                found[f"{prefix}{name}"] = "\n".join(parts)
                _module_texts(ctx, module, module_text, f"{prefix}{name}::", found)
                break


def has_makefile_only(ctx: Context) -> bool:
    return not any(ctx.path(name).is_file() for name in JUSTFILES) and ctx.path(MAKEFILE).is_file()


# --- just ---------------------------------------------------------------------------------------------


def dump(ctx: Context, name: str) -> subprocess.CompletedProcess[str] | None:
    """`just --justfile <name> --dump --dump-format json`, run once per file per run (the graph and the shadowing check both ask)."""
    reads.everything()
    key = f"dump:{name}"
    if key not in ctx.memo:
        ctx.memo[key] = ctx.run(just_command(ctx), "--justfile", name, "--dump", "--dump-format", "json", timeout=60)
    cached = ctx.memo[key]
    return cached if isinstance(cached, subprocess.CompletedProcess) else None


def _just(ctx: Context, name: str, text: str, modules: dict[str, str]) -> Gate:
    done = dump(ctx, name)
    if done is None:
        return Gate(name, text, unread="`just` is not installed or timed out", modules=modules)
    if done.returncode != 0:
        return Gate(name, text, unread=_last_line(done), modules=modules)
    try:
        graph = toml_table(json.loads(done.stdout))
    except json.JSONDecodeError:
        return Gate(name, text, unread="`just --dump` printed no JSON", modules=modules)
    flat = dict(flatten(graph, ""))
    known = set(flat)
    recipes: dict[str, Recipe] = {}
    for full, (prefix, recipe, assignments) in flat.items():
        body = "\n".join("".join(_fragment(part, assignments, 0) for part in as_list(line)) for line in as_list(recipe.get("body")))
        dependencies = as_tables(recipe.get("dependencies"))
        # A name written inside a module is relative to it: `lint: prepare` in `ui` reaches `ui::prepare`.
        names = [prefix + str(dep["recipe"]) for dep in dependencies]
        # An argument that is a recipe's name is an edge: check -> steps("lint") reaches lint.
        names += [
            found
            for dep in dependencies
            for arg in as_list(dep.get("arguments"))
            if isinstance(arg, str) and (found := next((n for n in (prefix + arg, arg) if n in known), None))
        ]
        names += [found for m in _JUST_CALL.findall(body) if (found := next((n for n in (prefix + m, m) if n in known), None))]
        recipes[full] = Recipe(
            tuple(dict.fromkeys(names)),
            body,
            *_shape(recipe, assignments),
            shebang=bool(recipe.get("shebang")),
            attributes=tuple(as_tables(recipe.get("attributes"))),
            doc=str(recipe.get("doc") or ""),
        )
    check = toml_table(toml_table(graph.get("recipes")).get("check"))
    stepped = tuple(
        dict.fromkeys(
            arg
            for dep in as_tables(check.get("dependencies"))
            if dep["recipe"] == "steps"
            for arg in as_list(dep.get("arguments"))
            if isinstance(arg, str)
        )
    )
    return Gate(name, text, recipes, stepped=stepped, modules=modules, module_files=_module_files(graph, ctx.repo))


_SHELLS = frozenset({"sh", "bash", "zsh", "dash"})
Shape = tuple[tuple[Parameter, ...], tuple[tuple[tuple[str, str], ...], ...], bool, bool]


def _shape(recipe: dict[str, object], assignments: dict[str, object]) -> Shape:
    """A recipe's parameters, its body as text and parameter pieces, whether a shell runs it, and whether each line is its own shell."""
    parameters = tuple(
        Parameter(str(p["name"]), str(p.get("kind", "singular")), next((str(x) for x in as_list(p.get("pattern"))), None))
        for p in as_tables(recipe.get("parameters"))
    )
    names = {p.name for p in parameters}
    lines = tuple(
        tuple(
            piece for part in as_list(line) for piece in ([("text", part)] if isinstance(part, str) else _pieces(part, assignments, names))
        )
        for line in as_list(recipe.get("body"))
    )
    scripts = [a["script"] for a in as_tables(recipe.get("attributes")) if "script" in a]
    if scripts:
        command = toml_table(scripts[0]).get("command", "bash")
        return parameters, lines, str(command).rsplit("/", 1)[-1] in _SHELLS, False
    if recipe.get("shebang"):
        first = "".join(text for kind, text in lines[0] if kind == "text") if lines else ""
        return parameters, lines, any(first.rstrip().endswith(sh) for sh in _SHELLS), False
    return parameters, lines, True, True


def _pieces(part: object, assignments: dict[str, object], names: set[str]) -> list[tuple[str, str]]:
    """An interpolation `{{ }}` as pieces: a lone parameter is ("param", name), a justfile variable its text, the rest ("safe", "")."""
    expressions = as_list(part)
    first = as_list(expressions[0] if expressions else None)
    if len(expressions) == 1 and first[:1] == ["variable"] and first[1] in names:
        return [("param", first[1])]
    if all(as_list(e)[:1] == ["variable"] and as_list(e)[1] in assignments for e in expressions):
        return [("text", _fragment(expressions, assignments, 0))]
    return [("safe", "")]


def _module_files(graph: dict[str, object], repo: Path) -> tuple[str, ...]:
    """Repo-relative path of every `mod` file as the dump's `source` names it (`mod x 'tools/x.just'`, `mod y` -> y.just), nested too."""
    found: list[str] = []
    stack = [graph]
    while stack:
        for sub in toml_table(stack.pop().get("modules")).values():
            module = toml_table(sub)
            stack.append(module)
            source = Path(str(module.get("source", ""))).resolve()
            if source.is_relative_to(repo.resolve()):
                found.append(source.relative_to(repo.resolve()).as_posix())
    return tuple(sorted(dict.fromkeys(found)))


# A recipe of the dump with its module's `folder::` prefix and assignments.
Flat = tuple[str, dict[str, object], dict[str, object]]


def flatten(graph: dict[str, object], prefix: str) -> Iterator[tuple[str, Flat]]:
    """Every recipe of the dump and of its `mod` modules, recursively, as `folder::recipe` -> (its module's prefix, recipe, assignments)."""
    assignments = {n: toml_table(a).get("value") for n, a in toml_table(graph.get("assignments")).items()}
    for name, recipe in toml_table(graph.get("recipes")).items():
        yield prefix + name, (prefix, toml_table(recipe), assignments)
    for module, sub in toml_table(graph.get("modules")).items():
        yield from flatten(toml_table(sub), f"{prefix}{module}::")


def _fragment(part: object, assignments: dict[str, object], depth: int) -> str:
    """A body line's piece: literal text, or a list of expressions interpolated from `{{ }}`."""
    if isinstance(part, str):
        return part
    return "".join(_expression(e, assignments, depth) for e in as_list(part))


def _expression(expr: object, assignments: dict[str, object], depth: int) -> str:
    if isinstance(expr, str):
        return expr
    kind, *rest = as_list(expr)
    if kind == "variable":
        value = assignments.get(str(rest[0]))
        # A recipe parameter is not an assignment: it stays `{{name}}`. Depth guards a self-referencing assignment.
        return _expression(value, assignments, depth + 1) if value is not None and depth < 8 else "{{" + str(rest[0]) + "}}"
    if kind == "call":
        return "just" if rest[0] == "just_executable" else "{{" + str(rest[0]) + "()}}"
    if kind == "concatenate":
        return "".join(_expression(e, assignments, depth) for e in rest)
    return "{{" + str(kind) + "}}"


def _last_line(done: subprocess.CompletedProcess[str]) -> str:
    lines = [line.strip() for line in (done.stderr or done.stdout).splitlines() if line.strip()]
    return next((line for line in lines if line.startswith("error")), lines[-1] if lines else "no output")
