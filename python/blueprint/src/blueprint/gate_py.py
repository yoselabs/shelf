from __future__ import annotations

import configparser
import fnmatch
import posixpath
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from blueprint import code_files, comment_ban, config, findings, gate_units, toolchain
from blueprint.gate_step import Limits, Step
from blueprint.model import Finding, FixedBy, failing, toml_table
from blueprint.model_walk import repository_root
from blueprint.profile import load_state, python_stack_folder
from blueprint.projects import python_members, python_tool_only, roots
from blueprint.tools import codespell as codespell_tool
from blueprint.tools.ruff import FILES as RUFF_FILES

LINT_CONFIGS = RUFF_FILES
SPELL_CONFIGS = ("pyproject.toml", codespell_tool.RC)
ENGINE = "uv run python -I -m"
CAPPER = "uv run python -m gate_runner capped"
DECLARED = "step-"
_STEP_NAME = re.compile(r"[a-z][a-z0-9-]*")
_TIMEOUT = 3600.0
_NO_DOCUMENTS = ("--extend-exclude", "*.md")
_EVERY_NAMED = ("--no-force-exclude",)


def root_step_name(name: str) -> str:
    return re.sub(r"^python-\d+-", "", name)


def _workspace_test_gaps(repo: Path, folder: str, members: tuple[str, ...]) -> list[str]:
    base = repo / folder
    data = tomllib.loads((base / "pyproject.toml").read_text())
    own = toml_table(data, "tool", "gate-runner", "python").get("repo-tests")
    planned = [repo / member / "tests" for member in members]
    if isinstance(own, str) and own:
        planned.append(base / own)
    return sorted(
        {
            file.relative_to(repo).as_posix()
            for project in (folder, *members)
            for pattern in gate_units.read_config(repo / project).test_roots
            for path in (repo / project).glob(pattern)
            for file in ([path] if path.is_file() else path.rglob("*.py"))
            if file.suffix == ".py"
            and (file.name.startswith("test_") or file.stem.endswith("_test"))
            and not any(file.is_relative_to(covered) for covered in planned)
        }
    )


def root_coverage(repo: Path, stacks: tuple[str, ...]) -> Finding | None:
    found_roots = roots(repo, load_state(repo).skip)
    python = [root for root in found_roots if root.language == "python" and not python_tool_only(repo, root, found_roots)]
    if inferred := [root.folder for root in python if not root.workspace and python_members(repo / root.folder)]:
        return failing(
            "the gate infers packages as a workspace in " + ", ".join(inferred),
            "declare a uv workspace with its listed members so the gate checks both the root and its packages",
            FixedBy.OWNER,
        )
    for root in python:
        members = {(Path(root.folder) / member).as_posix() for member in python_members(repo / root.folder).values()}
        if root.workspace and members != set(root.members):
            return failing(
                f"workspace {root.folder}/ members differ from the gate adapter: " + ", ".join(sorted(set(root.members) ^ members)),
                "give workspace members distinct folder names and directly list their paths; the gate must discover every listed member",
                FixedBy.OWNER,
            )
    if missed := [
        file for root in python if root.workspace and root.members for file in _workspace_test_gaps(repo, root.folder, root.members)
    ]:
        return failing(
            "workspace tests outside the gate plan: " + ", ".join(missed),
            "set [tool.gate-runner.python] repo-tests for workspace-root tests; put member tests under each member's tests/ "
            "until the workspace adapter supports other test paths",
            FixedBy.OWNER,
        )
    found = [root.folder for root in python]
    if len(found) == 1 and (found[0] != python_stack_folder(repo) or not {"python", "python-uv"} & set(stacks)):
        return failing(
            f"Python root {found[0]}/ is not detected by the gate",
            "the gate cannot check this single nested root yet; move its manifest and code to the repo root or one folder down, "
            "then render",
            FixedBy.OWNER,
        )
    return None


def manifest(repo: Path) -> Path:
    return config.manifest(repo)


def coverage_fail_under(repo: Path) -> float | None:
    try:
        data = tomllib.loads(manifest(repo).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    raw = toml_table(data, "tool", "coverage", "report").get("fail_under")
    return float(raw) if isinstance(raw, int | float) and not isinstance(raw, bool) else None


def gate(repo: Path) -> config.GateConfig:
    return config.tool(repo)[0].gate


def spell_paths(repo: Path) -> list[str]:
    return list(gate(repo).spell_paths)


def extra_steps(repo: Path) -> tuple[str, ...]:
    return gate(repo).steps


def generated(repo: Path, *, settings: config.GateConfig | None = None) -> tuple[config.Generated, ...]:
    return tuple(g for g in (settings or gate(repo)).generated if g.name and "{out}" in g.command and g.outputs)


def _inputs(reads: tuple[str, ...]) -> tuple[str, ...]:
    return (*reads, "*pyproject.toml") if reads else ("*",)


def generated_steps(entries: tuple[config.Generated, ...]) -> tuple[Step, ...]:
    return tuple(
        Step(
            f"generated-{g.name}",
            (f"{ENGINE} blueprint.generated {g.name}",),
            (f"# {g.name}: what `{g.command}` writes into a temp folder equals the committed {', '.join(g.outputs)}.",),
            reads=_inputs((*(o if Path(o).suffix else f"{o}/*" for o in g.outputs), *g.reads) if g.reads else ()),
            needs=g.needs,
        )
        for g in entries
    )


def declared(repo: Path, *, settings: config.GateConfig | None = None) -> tuple[Step, ...]:
    out = []
    for d in (settings or gate(repo)).declared:
        command = d.run[0].strip() if d.run else ""
        if not (_STEP_NAME.fullmatch(d.name) and command and "\n" not in command):
            continue
        cap = d.limits.max_rss_mb
        doc = f"# {d.name}: the declared command" + (f", its tree capped at {cap} MB resident" if cap else "") + "."
        run = (command.replace("{{", '{{ "{{" }}'),)
        out.append(Step(f"{DECLARED}{d.name}", run, (doc,), reads=_inputs(d.reads or ()), needs=d.needs, limits=Limits(cap), env=d.env))
    return tuple(out)


def release_gate(repo: Path) -> bool:
    return gate(repo).release_gate


def adr_index(repo: Path) -> bool:
    return gate(repo).adr_index


def norm(path: str) -> str:
    clean = posixpath.normpath(path.strip() or ".")
    return "" if clean == "." else clean.removeprefix("./")


def under(path: str, roots: list[str]) -> bool:
    if not roots:
        return True
    return any((not r and not path.startswith("../")) or path == r or path.startswith(f"{r}/") for r in map(norm, roots))


def _globs(repo: Path, paths: list[str]) -> list[str]:
    if not paths:
        return ["*"]
    return [f"{p}/*" if p and (repo / p).is_dir() else p or "*" for p in map(norm, paths)]


def anchor(repo: Path) -> tuple[Path, str]:
    if (repo / ".git").exists():
        return repo, ""
    here = repo.resolve()
    top = repository_root(here)
    return top, "" if top == here else f"{here.relative_to(top).as_posix()}/"


def code(repo: Path, *languages: str) -> list[str] | None:
    top, prefix = anchor(repo)
    found: list[str] = []
    for language in languages:
        files = code_files.listed(top, language)
        if files is None:
            return None
        found += files
    python = [root.folder for root in roots(top, load_state(top).skip) if root.language == code_files.PYTHON]
    if len(python) > 1:
        folder = prefix.rstrip("/") or "."
        found = [
            f
            for f in found
            if max((p for p in python if p == "." or f.startswith(f"{p}/")), key=lambda p: len(Path(p).parts), default=python[0]) == folder
        ]
    return [posixpath.relpath(f, prefix or ".") for f in sorted(found)]


def everywhere(repo: Path) -> str:
    return "../" * anchor(repo)[1].count("/") + "*"


def changed(repo: Path, globs: list[str], configs: tuple[str, ...], *, scope: str) -> list[str] | None:
    top, prefix = anchor(repo)
    cmd = [sys.executable, "-m", "gate_runner", "changed", "--scope", scope]
    for name in configs:
        if (repo / name).is_file():
            cmd += ["--config", f"{prefix}{name}"]
    if configs and (source := config.engine_file(repo)) and source.is_relative_to(top.resolve()):
        cmd += ["--config", source.relative_to(top.resolve()).as_posix()]
    done = subprocess.run(
        cmd + [posixpath.normpath(f"{prefix}{g}") for g in globs], cwd=top, capture_output=True, check=False, timeout=_TIMEOUT
    )
    if done.returncode != 0:
        return None
    return [posixpath.relpath(f, prefix or ".") for f in done.stdout.decode().split("\0") if f]


def call_tool(cmd: list[str], repo: Path) -> int:
    done = findings.run_tool(repo, cmd)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    warned = findings.refuse_warnings("gate", findings.warnings_in(done))
    return done.returncode or warned


def lint(repo: Path) -> int:
    linted, spelled = _run_lint(repo, only_changed=False), _run_spell(repo, only_changed=False)
    return linted or spelled or comment_ban.judge(anchor(repo)[0])


def lint_changed(repo: Path) -> int:
    linted, spelled = _run_lint(repo, only_changed=True), _run_spell(repo, only_changed=True)
    return linted or spelled or comment_ban.judge(anchor(repo)[0])


def _run_lint(repo: Path, *, only_changed: bool) -> int:
    files = code(repo, code_files.PYTHON)
    targets, unit = (["."], "paths") if files is None else (files, "files")
    if only_changed:
        picked = changed(repo, [everywhere(repo)], LINT_CONFIGS, scope="changed")
        if picked is not None:
            targets = picked if files is None else [f for f in files if f in set(picked)]
            targets = [f for f in targets if f.endswith((".py", ".pyi")) or files is not None]
    if not targets:
        sys.stdout.write("skipped lint: no Python file changed\n")
        return 0
    sys.stdout.write(f"gate-note: {len(targets)} {unit}\n")
    checked = judged_ruff(repo, targets, only_these=only_changed or files is None)
    ruff = toolchain.for_stack("python").argv("ruff", repo)
    judged = code_files.laid_out(targets, repo)
    formatted = call_tool([*ruff, "format", "--check", *_NO_DOCUMENTS, *_EVERY_NAMED, *judged], repo) if judged else 0
    return checked or formatted


def search_paths(folder: Path) -> list[str]:
    top, prefix = anchor(folder)
    out = list[str]()
    for module in load_state(top).modules:
        if module.stack == code_files.PYTHON and module.path != "." and not (top / module.path / "pyproject.toml").is_file():
            out += ["--search-path", "../" * prefix.count("/") + module.path]
    return out


def judged_ruff(folder: Path, targets: list[str], *, only_these: bool) -> int:
    top, prefix = anchor(folder)
    read = [posixpath.normpath(f"{prefix}{t}") for t in targets] if only_these else None
    return findings.judge(top, findings.ruff(top, folder, targets), read)


def format_(repo: Path) -> int:
    files = code(repo, code_files.PYTHON)
    if files is None:
        sys.stderr.write("format: git cannot list files; nothing touched\n")
        return 2
    judged = code_files.writable(files, repo)
    if judged == []:
        return 0
    ruff = toolchain.for_stack("python").argv("ruff", repo)
    return call_tool([*ruff, "format", *_NO_DOCUMENTS, *_EVERY_NAMED, *judged], repo)


def spell(repo: Path) -> int:
    return _run_spell(repo, only_changed=False)


def spell_changed(repo: Path) -> int:
    return _run_spell(repo, only_changed=True)


def walked(path: str, roots: list[str]) -> bool:
    hidden = any(part.startswith(".") for part in path.split("/"))
    return not hidden and under(path, roots)


def skip_patterns(repo: Path) -> list[str]:
    manifest = repo / "pyproject.toml"
    table = toml_table(tomllib.loads(manifest.read_text(encoding="utf-8")), "tool", "codespell") if manifest.is_file() else {}
    if (rc := repo / codespell_tool.RC).is_file():
        parsed = configparser.ConfigParser(interpolation=None)
        parsed.read(rc, encoding="utf-8")
        table = {**table, **(dict(parsed["codespell"]) if parsed.has_section("codespell") else {})}
    found = table.get("skip", "")
    spelled = found if isinstance(found, list) else str(found).split(",")
    return [word for item in spelled if (word := str(item).strip())]


def skipped(path: str, patterns: list[str]) -> bool:
    parts = path.split("/")
    for end in range(1, len(parts) + 1):
        if parts[end - 1] == "..":
            continue
        prefix = "/".join(parts[:end])
        names = (parts[end - 1], prefix, f"./{prefix}")
        if any(fnmatch.fnmatch(name, pattern) for name in names for pattern in patterns):
            return True
    return False


def _run_spell(repo: Path, *, only_changed: bool) -> int:
    paths = spell_paths(repo)
    files = code(repo, code_files.PYTHON, code_files.SHELL, code_files.NODE) or []
    patterns = skip_patterns(repo)
    targets = [*(paths or ["."]), *(f for f in files if not walked(f, paths) and not skipped(f, patterns))]
    if only_changed:
        picked = changed(repo, [*_globs(repo, paths), everywhere(repo)], SPELL_CONFIGS, scope="changed")
        if picked is not None:
            targets = [f for f in picked if f in set(files) or (under(f, paths) and (paths or not f.startswith("..")))]
            targets = [f for f in targets if not skipped(f, patterns)]
            if not targets:
                sys.stdout.write("skipped spell: no file changed\n")
                return 0
    return call_tool([*toolchain.for_stack("python").argv("codespell", repo), *targets], repo)


def python_template(text: str, folder: Path) -> str:
    replacements = dict.fromkeys(("INVOKED", "DEPS_ENV", "DEPS_SELECT", "DEPS_REACHED"), "")
    if (folder / "pyproject.toml").is_file() and "workspace" in toml_table(
        tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8")), "tool", "uv"
    ):
        invoked = 'GATE_INVOKED_FROM="${GATE_INVOKED_FROM:-{{ invocation_directory() }}}" '
        replacements.update(
            INVOKED=invoked,
            DEPS_ENV=f"    export {invoked.rstrip()}\n",
            DEPS_SELECT=(
                "    member=$(uv run python -c 'import os; from pathlib import Path; "
                'from blueprint.gate_member import selected; print(selected(Path.cwd(), os.environ) or "")\')\n'
            ),
            DEPS_REACHED='[ "{{ scope }}" != all ] && [ -n "$member" ]; then reached=${member##*/}; elif ',
        )
    for name, replacement in replacements.items():
        text = text.replace(f"@MEMBER_{name}@", replacement)
    return text
