from __future__ import annotations

import ast
import importlib.util
import sys
import sysconfig
from contextlib import nullcontext
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.testing import run_cli
from hypothesis import given
from hypothesis import strategies as st
from pydantic import TypeAdapter

from blueprint import (
    adoption_moves,
    code_files,
    comment_ban,
    comment_directives,
    comment_frozen,
    comment_sources,
    findings,
    gate_fix,
    python_cleanup,
    schema_types,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.testing import Repo


def _rules(repo: Repo, name: str, text: str) -> list[str]:
    repo.write(name, text)
    return [hit.rule for hit in comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)]


@pytest.mark.parametrize(
    ("name", "comment", "body"),
    [
        ("bundle.js", "// note\n", "const value = 1;\n"),
        ("app.ts", "// note\n", "const value = 1;\n"),
        ("run.sh", "# note\n", "echo 1\n"),
    ],
)
def test_non_python_comments_do_not_reread_the_source_for_launcher_checks(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, name: str, comment: str, body: str
) -> None:
    reads: list[Path] = []
    path_class = type(repo.root)
    original = path_class.read_bytes

    def read(path: Path) -> bytes:
        if path == repo.root / name:
            reads.append(path)
        return original(path)

    monkeypatch.setattr(path_class, "read_bytes", read)
    rules = _rules(repo, name, comment * 25 + body)
    assert len(rules) == 25
    assert all(rule.endswith("no-comment") for rule in rules)
    assert reads == []


@pytest.mark.parametrize(
    "text",
    [
        "#!/usr/bin/env python3\n# /// script\n# dependencies = []\n# ///\nx = 1\n",
        "import a  # noqa: PLC0415  # type: ignore[missing-import]\n",
        's = "# not a comment"\nd = """data"""\n',
        '@mcp.tool()\ndef search():\n    """Read by MCP."""\n    return 1\n',
        'server.tool(search, description="Search.")\n',
        '@read(open_world=False)\ndef f():\n    """Read as help."""\n    return 1\n',
        '@app.command("go")\ndef go():\n    """Read by the CLI."""\n',
        'class Query(BaseModel):\n    """Read by the schema."""\n',
        '"""Read as help."""\nimport argparse\nargparse.ArgumentParser(description=__doc__)\n',
        'cli = VerbCli({"a": a}, docs={"a": "Do a."})\n',
    ],
)
def test_what_a_program_reads_stays(repo: Repo, text: str) -> None:
    assert _rules(repo, "a.py", text) == []


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("# why\nx = 1\n", "py-no-comment"),
        ('"""Module."""\nx = 1\n', "py-no-docstring"),
        ('class A:\n    """Doc."""\n', "py-no-docstring-sole"),
        ('x = 1\n"""A note."""\n', "py-no-docstring"),
        ("x = 1  # noqa: E501 because it is long\n", "py-directive-prose"),
        ('cli = VerbCli({"a": a})\n', "py-cli-needs-help"),
        ("server.tool(search)\n", "py-tool-needs-description"),
        ("# ast-grep-ignore\nx = 1\n", "ast-grep-ignore"),
    ],
)
def test_the_rest_fails(repo: Repo, text: str, rule: str) -> None:
    assert rule in _rules(repo, "a.py", text)


@pytest.mark.parametrize(
    ("name", "text", "rules"),
    [
        ("a.ts", "// why\nconst a = 1;\n", ["ts-no-comment"]),
        ("a.js", "/** Doc. */\nconst a = 1;\n", ["tsx-no-comment"]),
        ("a.ts", "// @ts-expect-error\nconst a: number = '';\nconst s = '// no';\n", []),
        ("a.sh", "#!/bin/sh\n# why\necho '# no'\n", ["sh-no-comment"]),
        ("a.sh", "#!/bin/sh\n# shellcheck disable=SC2086\necho $1\n", []),
        ("run-it", "#!/usr/bin/env bash\necho 1 # why\n", ["sh-no-comment"]),
        ("run-it", "#!/usr/bin/env python3\n# why\n", ["py-no-comment"]),
    ],
)
def test_the_other_languages(repo: Repo, name: str, text: str, rules: list[str]) -> None:
    assert _rules(repo, name, text) == rules


@pytest.mark.parametrize(
    "annotation",
    [
        "/** @type {number} */",
        "/** @typedef {Object} Settings */",
        "/** @param {string} name The name. */",
        "/** @template T */",
        "/** Handles a name.\n * @param {string} name\n */",
        "// @ts-check",
        "// @ts-expect-error",
        "// @vitest-environment jsdom",
        "/** @jsx h */",
        "/** @jsxFrag Fragment */",
        "/** @jsxImportSource preact */",
        "/** @jsxRuntime automatic */",
        '/* webpackChunkName: "settings" */',
        "/* @vite-ignore */",
        "//# sourceMappingURL=config.js.map",
        "/*! Copyright the authors */",
        "/** @license MIT */",
        "/** Copyright the authors.\n * @license MIT\n */",
    ],
)
def test_tool_read_javascript_comments_survive_beside_rejected_prose(repo: Repo, annotation: str) -> None:
    name = "config.js"
    assert comment_directives.whole(annotation, comment_directives.RULES.directives)
    source = annotation + "\n// ordinary prose\nexport const value = 1;\n"
    assert _rules(repo, name, source) == ["tsx-no-comment"]
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert (repo.root / name).read_text() == annotation + "\nexport const value = 1;\n"
    assert comment_ban.judge(repo.root, [name]) == 0


@pytest.mark.parametrize("name", ["a.ts", "a.tsx"])
@pytest.mark.parametrize(
    "annotation",
    [
        "// @ts-check",
        "// @vitest-environment jsdom",
        "/** @jsxImportSource preact */",
        '/* webpackChunkName: "settings" */',
        "/* @vite-ignore */",
        "//# sourceMappingURL=a.js.map",
        "/*! Copyright the authors */",
        "/** @license MIT */",
    ],
)
def test_tool_read_typescript_comments_survive(repo: Repo, name: str, annotation: str) -> None:
    assert _rules(repo, name, annotation + "\nexport const value = 1;\n") == []


@pytest.mark.parametrize(("name", "rule"), [("a.ts", "ts-no-comment"), ("a.tsx", "tsx-no-comment")])
def test_typescript_type_tags_are_prose(repo: Repo, name: str, rule: str) -> None:
    text = "/** Handles a name.\n * @param name The name.\n */\nexport const value = 1;\n"
    assert _rules(repo, name, text) == [rule]


def test_typescript_prose_jsdoc_is_still_removed(repo: Repo) -> None:
    assert _rules(repo, "config.ts", "/** Explains the code. */\nexport const value = 1;\n") == ["ts-no-comment"]
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert (repo.root / "config.ts").read_text() == "export const value = 1;\n"


@pytest.mark.parametrize("name", ["config.js", "config.jsx", "config.mjs", ".dependency-cruiser.cjs"])
@pytest.mark.parametrize(
    ("annotation", "kept"),
    [
        ("/** @type {import('dependency-cruiser').IConfiguration} */", True),
        ('/** @type {import("x").Y} */', True),
        ("/** @type {import('x').Y} explanation */", True),
        ("/** explanation @type {import('x').Y} */", False),
        ("/** @type {import('x').Y} @see elsewhere */", True),
        ("/* @type {import('x').Y} */", False),
        ("/** @type {import('x\").Y} */", True),
    ],
)
def test_jsdoc_type_annotations_survive_comment_checks_and_stripping(repo: Repo, name: str, annotation: str, *, kept: bool) -> None:
    body = "module.exports = {};\n"
    source = annotation + "\n" + body
    rules = _rules(repo, name, source)
    assert bool(rules) is not kept
    assert comment_ban.judge(repo.root, [name]) == (0 if kept else 1)
    assert comment_directives.bare(annotation) == (annotation if kept else None)
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert (repo.root / name).read_text() == (source if kept else body)


def test_a_rendered_file_and_an_untracked_ignored_file_are_left_out(repo: Repo) -> None:
    repo.write(".config/blueprint/workspace-init", "#!/bin/sh\n# rendered\n")
    repo.write(".gitignore", "out/\n")
    repo.write("out/a.py", "# why\n")
    repo.write(".ignore", "kept.py\n")
    repo.write("kept.py", "# why\n")
    assert [h.path for h in comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)] == ["kept.py"]


def test_the_fix_removes_without_changing_behaviour(repo: Repo) -> None:
    before = (
        '#!/usr/bin/env python3\n"""Module."""\n\n# leading\nx = "# kept"  # trailing\ny = 2  # noqa: E501 too long to split\n\n\n'
        'class A:\n    """Doc."""\n\n\ndef f(a):\n    """Doc."""\n    # inner\n    return a\n'
    )
    repo.write("a.py", before)
    repo.write("a.ts", "const a = 1; // why\n/*\n * block\n */\nconst b = 2 /* mid */ + a;\n")
    assert run_cli(["gate", "comments", "--fix", "--repo", str(repo.root)]).returncode == 0
    assert (repo.root / "a.py").read_text() == (
        '#!/usr/bin/env python3\n\nx = "# kept"\ny = 2  # noqa: E501\n\n\nclass A:\n    pass\n\n\ndef f(a):\n    return a\n'
    )
    assert (repo.root / "a.ts").read_text() == "const a = 1;\nconst b = 2  + a;\n"


def test_the_message_says_what_to_do_and_the_owners_approval_is_the_exit(repo: Repo) -> None:
    repo.write("a.py", "# why\nx = 1\n")
    repo.commit()
    result = run_cli(["gate", "comments", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "a.py:1: py-no-comment" in result.stdout
    assert "rewrite or rethink it" in result.stdout
    repo.write(
        ".config/blueprint.toml",
        '[[approval]]\nrule = "ban:py-no-comment"\nfile = "a.py"\ncount = 1\nreason = "r"\ndecided_by = "owner"\n'
        "confirmed_on = 2026-01-01\n",
    )
    assert run_cli(["gate", "comments", "--repo", str(repo.root)]).returncode == 0


@given(st.lists(st.sampled_from(["# noqa: E501", "# type: ignore[x]", "# lossy-ok: display", " because", "  ", "#"])).map("".join))
def test_cutting_the_prose_of_a_directive_is_final(comment: str) -> None:
    kept = comment_directives.bare(comment)
    assert kept is None or comment_directives.bare(kept) == kept


def test_a_detection_approval_does_not_allow_inline_silencers(repo: Repo) -> None:
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "detection"\nscope = "cases"\nreason = "fixtures"\nexpires = 2999-01-01\n'
        'decided_by = "owner"\nconfirmed_on = "2026-01-02"\n',
    )
    repo.write("cases/a.py", "x = 1  # ast-grep-ignore\n")
    repo.write("b.py", "# why\n")
    hits = comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)
    assert any(hit.path == "cases/a.py" and hit.rule == "ast-grep-ignore" for hit in hits)
    assert any(hit.path == "b.py" and hit.rule == "py-no-comment" for hit in hits)


def test_cutting_prose_keeps_every_directive_in_order() -> None:
    both = "# noqa: E501 long  # type: ignore[x] stubs  # noqa: B006"
    assert comment_directives.bare(both) == "# noqa: E501  # type: ignore[x]  # noqa: B006"


_DOCUMENTED = 'def docs():\n    """Read by the registering call."""\n    return 1\n'


@pytest.mark.parametrize(
    ("registers", "rule"),
    [
        ('app.include(Cls, group="g")\n', "py-group-needs-description"),
        ('cli = app.build_cli(commands={"docs": docs})\n', "py-commands-need-docs"),
        ('cli = Cli(verbs, commands={"docs": docs})\n', "py-commands-need-docs"),
        ('check("a.b", "s", applies=docs)\n', "py-applies-needs-text"),
    ],
)
def test_a_call_that_reads_a_docstring_stops_the_fix(repo: Repo, registers: str, rule: str) -> None:
    repo.write("cli.py", registers)
    repo.write("docs.py", f"# why\n{_DOCUMENTED}")
    result = run_cli(["gate", "comments", "--fix", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert f"cli.py:1: {rule}" in result.stdout
    assert "no docstring was removed" in result.stdout
    assert (repo.root / "docs.py").read_text() == _DOCUMENTED


@pytest.mark.parametrize(
    "registers",
    [
        'app.include(Cls, group="g", description="Group.")\n',
        "app.include(Cls, group=None)\n",
        "app.include_router(router)\n",
        'cli = app.build_cli(commands={"docs": docs}, command_docs={"docs": "Docs."})\n',
        'check("a.b", "s", applies=docs, applies_when="always here")\n',
    ],
)
def test_a_call_with_its_text_is_clean(repo: Repo, registers: str) -> None:
    assert _rules(repo, "a.py", registers) == []


@pytest.mark.parametrize(
    "text",
    [
        '@dataclass\nclass A:\n    """Schema text."""\n\n    x: int\n',
        '@dataclasses.dataclass(frozen=True)\nclass A:\n    """Schema text."""\n\n    x: int\n',
        'class A(enum.StrEnum):\n    """Schema text."""\n\n    B = "b"\n',
        'class A(Enum):\n    """Schema text."""\n',
        '@typing.dataclass_transform()\ndef record(cls):\n    return cls\n\n\n@record\nclass A:\n    """Schema text."""\n\n    x: int\n',
        'class A(TypedDict, total=False):\n    """Schema text."""\n\n    x: int\n',
        'class A(TypedDict):\n    x: int\n\n\nclass B(A):\n    """Schema text."""\n\n    y: int\n',
    ],
)
def test_a_schema_type_docstring_is_refused_and_never_removed(repo: Repo, text: str) -> None:
    repo.write("a.py", text)
    result = run_cli(["gate", "comments", "--fix", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "py-schema-docstring" in result.stdout
    assert "Field(description=" in result.stdout
    assert (repo.root / "a.py").read_text() == text


@pytest.mark.parametrize(
    "text",
    [
        '__doc__ = "text"\n',
        'run.__doc__ = "text"\n',
        'setattr(run, "__doc__", "text")\n',
        'run.__doc__: str = "text"\n',
    ],
)
def test_a_docstring_cannot_come_back_by_assignment(repo: Repo, text: str) -> None:
    assert "py-no-doc-assign" in _rules(repo, "a.py", text)


_MARKERS = (
    '[[marker]]\nname = "lossy-ok:"\nvalues = ["display", "parse"]\n'
    '[[marker]]\nname = "a2effect: may-raise"\nnames = true\n'
    '[[marker]]\nname = "verbs: raw"\n'
)


@pytest.mark.parametrize(
    "text",
    [
        "x = 1  # lossy-ok: display\n",
        "x = 1  # noqa: E501  # lossy-ok: parse\n",
        "def f():\n    pass  # a2effect: may-raise ValueError, httpx.TimeoutException\n",
        "x = 1  # verbs: raw\n",
    ],
)
def test_a_marker_stays_only_where_the_repo_declares_it(repo: Repo, text: str) -> None:
    assert "py-no-comment" in _rules(repo, "a.py", text) or "py-directive-prose" in _rules(repo, "a.py", text)
    repo.write(".config/blueprint.toml", _MARKERS)
    assert _rules(repo, "a.py", text) == []


@pytest.mark.parametrize(
    ("comment", "kept"),
    [
        ("# lossy-ok: display because it is shown", "# lossy-ok: display"),
        ("# a2effect: may-raise ValueError on a bad date", "# a2effect: may-raise ValueError"),
        ("# verbs: raw the job spoke is not the agent MCP", "# verbs: raw"),
    ],
)
def test_the_prose_behind_a_marker_is_cut_and_the_marker_kept(repo: Repo, comment: str, kept: str) -> None:
    repo.write(".config/blueprint.toml", _MARKERS)
    repo.write("a.py", f"x = 1  {comment}\n")
    assert run_cli(["gate", "comments", "--fix", "--repo", str(repo.root)]).returncode == 0
    assert (repo.root / "a.py").read_text() == f"x = 1  {kept}\n"


@pytest.mark.parametrize("comment", ["# lossy-ok: because", "# why: this is here", "# a2effect: may-raise"])
def test_a_marker_takes_only_its_declared_argument(repo: Repo, comment: str) -> None:
    repo.write(".config/blueprint.toml", _MARKERS)
    assert _rules(repo, "a.py", f"x = 1  {comment}\n") == ["py-no-comment"]


@pytest.mark.parametrize(
    "declared",
    ['name = "any sentence at all: here"', 'name = "why"', 'name = "why:"\nvalues = ["a whole sentence"]'],
)
def test_a_marker_that_could_hold_prose_is_refused(repo: Repo, declared: str) -> None:
    repo.write(".config/blueprint.toml", f"[[marker]]\n{declared}\n")
    repo.write("a.py", "x = 1\n")
    result = run_cli(["gate", "comments", "--repo", str(repo.root)])
    assert result.returncode == 2
    assert "[[marker]]" in result.stderr


@pytest.mark.serial
@given(st.lists(st.tuples(st.sampled_from("ABC"), st.sampled_from(["A", "B", "C", "Enum", "BaseModel"])), max_size=6))
def test_docstrings_of_holds_or_publishes_never_both(pairs: list[tuple[str, str]]) -> None:
    source = "".join(f'class {name}({base}):\n    """D."""\n' for name, base in pairs)
    published, held, unread = schema_types.docstrings_of({"a.py": source.encode(), "b.py": b"("})
    assert not published & held
    assert unread == {"b.py"}


def test_a_file_the_parser_refuses_keeps_its_docstrings(repo: Repo) -> None:
    text = 'class A:\n    """Doc."""\n\n    x = (\n'
    repo.write("a.py", text)
    result = run_cli(["gate", "comments", "--fix", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "not checked" in result.stdout
    assert "py-no-docstring" not in result.stdout
    assert (repo.root / "a.py").read_text() == text


def _no_scripts(folder: Path) -> Callable[[str], str]:
    def get_path(name: str) -> str:
        return str(folder / name)

    return get_path


def test_the_parser_is_found_in_its_installed_package_when_the_running_environment_has_no_copy_of_its_script(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sysconfig, "get_path", _no_scripts(tmp_path))
    assert _rules(repo, "a.py", "# why\nx = 1\n") == ["py-no-comment"]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.test.mjs", "// @vitest-environment jsdom\nexport const x = 1;\n"),
        ("a.test.ts", "/** @jest-environment jsdom */\nexport const x = 1;\n"),
    ],
)
def test_the_environment_a_test_runner_reads_from_a_comment_stays(repo: Repo, name: str, text: str) -> None:
    assert _rules(repo, name, text) == []


def test_a_node_modules_declared_build_output_is_generated_so_no_linter_reads_it(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[module]]\npath = "ui"\nstack = "node"\nbuild = "served"\n')
    repo.write("ui/pnpm-lock.yaml", "")
    repo.write("ui/vite.config.ts", "export default {}\n")
    repo.write("served/app.js", "// bundled\nexport const x = 1;\n")
    repo.write("ui/src/a.js", "export const x = 1;\n")
    assert "served/app.js" not in comment_sources.code(repo.root)
    assert "served/app.js" not in (code_files.listed(repo.root, code_files.NODE) or [])
    assert "ui/src/a.js" in (code_files.listed(repo.root, code_files.NODE) or [])


_RECORD = 'from dataclasses import dataclass\n\n\n@dataclass\nclass A:\n    """Doc."""\n\n    x: int = 0\n'


@pytest.mark.parametrize(
    ("elsewhere", "removed"),
    [
        ("import os\n", True),
        ("from pydantic import TypeAdapter\n", False),
        ("import fastmcp\n", False),
        ("from a import A\n\nprint(A.__doc__)\n", False),
    ],
)
def test_a_record_docstring_goes_at_adoption_only_where_no_code_can_publish_it(repo: Repo, elsewhere: str, *, removed: bool) -> None:
    repo.write("a.py", _RECORD)
    repo.write("b.py", elsewhere)
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=comment_ban.publishes_records(repo.root))
    assert ('"""Doc."""' not in (repo.root / "a.py").read_text(encoding="utf-8")) is removed


_PYDANTIC = '[project]\nname = "c"\nversion = "0.1.0"\ndependencies = ["pydantic>=2.7,<3"]\n'
_RECORDS = (
    "from __future__ import annotations\n\nfrom dataclasses import dataclass\nfrom typing import TypedDict\n\n\n"
    '@dataclass(frozen=True)\nclass Plain:\n    """Schema text.\n\n    Second line.\n    """\n\n    x: int = 0\n\n\n'
    'class Mapped(TypedDict):\n    """A "quoted" one."""\n\n    y: int\n'
)


def _schemas(path: Path) -> list[object]:
    spec = importlib.util.spec_from_file_location("records_under_test", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module.__name__] = module
    try:
        spec.loader.exec_module(module)
        return [TypeAdapter(module.__dict__[name]).json_schema() for name in ("Plain", "Mapped")]
    finally:
        del sys.modules[module.__name__]


def test_a_published_schema_docstring_moves_into_the_schema_config_and_the_schema_is_unchanged(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYDANTIC)
    path = repo.write("a.py", _RECORDS)
    before = _schemas(path)
    repo.write("evals/x/fixtures/a.py", _RECORDS)
    assert adoption_moves.move_schema_docstrings(repo.root) == ["a.py"]
    assert '"""' not in path.read_text(encoding="utf-8")
    assert _schemas(path) == before
    assert (repo.root / "evals/x/fixtures/a.py").read_bytes() == _RECORDS.encode()


def test_a_docstring_that_cannot_move_stays_and_the_others_move(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYDANTIC)
    path = repo.write("a.py", _RECORDS + '\n\nfrom enum import Enum\n\n\nclass Kind(Enum):\n    """Kept."""\n\n    A = 1\n')
    adoption_moves.move_schema_docstrings(repo.root)
    text = path.read_text(encoding="utf-8")
    assert '"""Kept."""' in text
    assert "Second line." in text
    assert '"""Schema text.' not in text


def test_a_group_registered_without_text_gets_its_class_docstring_as_description(repo: Repo) -> None:
    repo.write("a.py", 'class Cls:\n    """Group text."""\n')
    repo.write("b.py", 'from a import Cls\n\napp.include(Cls, group="g")\n')
    sample = 'from a import Cls\n\napp.include(Cls, group="g")\n'
    repo.write("tests/fixtures/b.py", sample)
    assert adoption_moves.describe_and_move(repo.root) == ["b.py"]
    text = (repo.root / "b.py").read_text(encoding="utf-8")
    assert 'app.include(Cls, group="g", description="Group text.")' in text
    assert (repo.root / "tests/fixtures/b.py").read_bytes() == sample.encode()


_UNMOVABLE = 'from enum import Enum\n\n\nclass Kind(Enum):\n    """Kept."""\n\n    A = 1\n'


def test_a_schema_docstring_that_cannot_move_is_frozen_and_only_shrinks(repo: Repo) -> None:
    repo.write("a.py", _UNMOVABLE)
    repo.write("b.py", "import pydantic\n")
    repo.commit()

    def left() -> list[str]:
        hits = comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)
        return [hit.path for hit in comment_frozen.unfrozen(repo.root, hits, date(2026, 12, 25))]

    assert left() == ["a.py"]
    repo.write(".config/rule-floor.json", '{"comments:py-schema-docstring a.py": 1}\n')
    assert left() == []
    repo.write("a.py", _UNMOVABLE + '\n\nclass Other(Enum):\n    """New."""\n')
    assert left() == ["a.py", "a.py"]


def test_sample_data_comments_are_left_and_a_fixtures_folder_elsewhere_is_ordinary_code(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n')
    repo.write("tests/fixtures/a.py", "# planted\nA = 1\n")
    repo.write("src/fixtures/b.py", "# mine\nB = 1\n")
    repo.commit()

    def left() -> list[str]:
        hits = comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)
        return [f"{hit.path}:{hit.line}" for hit in comment_frozen.unfrozen(repo.root, hits, date(2026, 12, 26))]

    assert left() == ["src/fixtures/b.py:1"]
    repo.write(".config/rule-floor.json", '{"comments:py-no-comment src/fixtures/b.py": 1}\n')
    assert left() == ["src/fixtures/b.py:1"]


def test_the_call_that_keeps_every_docstring_is_named_before_what_it_keeps(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("a.py", 'def documented():\n    """Read by the call."""\n    return 1\n')
    repo.write("z.py", "app.include(router, group=router.slug)\n")
    repo.commit()
    assert comment_ban.judge(repo.root) == 1
    assert capsys.readouterr().out.startswith("z.py:1: py-group-needs-description\n")


@given(st.text(alphabet="abc_", min_size=1).filter(str.isidentifier), st.lists(st.sampled_from(["()", "[0]"]), max_size=3))
def test_last_name_is_the_name_behind_any_calls_and_subscripts(name: str, wraps: list[str]) -> None:
    node = ast.parse(f"pkg.{name}{''.join(wraps)}", mode="eval").body
    assert schema_types.last_name(node) == name


@pytest.mark.parametrize(
    "reader",
    [
        "import package\nassert package.__doc__ == 'Published usage.'\n",
        "from inspect import getdoc as documentation\nimport package\nassert documentation(package) == 'Published usage.'\n",
        "import package\nassert getattr(package, '__doc__') == 'Published usage.'\n",
        "import package\nassert vars(package)['__doc__'] == 'Published usage.'\n",
        "from package import __doc__ as text\nassert text == 'Published usage.'\n",
        "import package\nalias = package\nassert alias.__doc__ == 'Published usage.'\n",
    ],
)
def test_cleanup_keeps_package_text_consumed_only_by_a_cross_file_test(repo: Repo, reader: str) -> None:
    source = '"""Published usage."""\nVALUE = 1\n'
    repo.write("package/__init__.py", source)
    repo.write("tests/test_package.py", reader)
    comment_ban.fix(repo.root, {"package/__init__.py": code_files.PYTHON}, records_published=True)
    after = (repo.root / "package/__init__.py").read_text()
    assert ast.get_docstring(ast.parse(after), clean=False) == "Published usage."
    assert after == source
    assert not comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)


@pytest.mark.parametrize(
    ("source", "reader"),
    [
        ('"""Published usage."""\nVALUE = 1\n', "import argparse\nimport package\nargparse.ArgumentParser(description=package.__doc__)\n"),
        (
            'def run():\n    """Published usage."""\n    return 1\n',
            "from inspect import getdoc\nfrom package import run\nassert getdoc(run) == 'Published usage.'\n",
        ),
        ('from click import command as exposed\n@exposed()\ndef run():\n    """Published usage."""\n    return 1\n', ""),
        (
            'from fastmcp import FastMCP\nserver = FastMCP("test")\n@server.tool()\ndef run():\n    """Published usage."""\n    return 1\n',
            "",
        ),
        ('from typer import Typer\napp = Typer()\n@app.command()\ndef run():\n    """Published usage."""\n    return 1\n', ""),
        ('from pydantic import BaseModel as Model\nclass Query(Model):\n    """Published usage."""\n    value: str\n', ""),
        (
            (
                "from pydantic import BaseModel, ConfigDict\nclass Query(BaseModel):\n"
                '    model_config = ConfigDict(use_attribute_docstrings=True)\n    value: str\n    """Published usage."""\n'
            ),
            "",
        ),
        (
            'def run():\n    """Published usage."""\n    return 1\n',
            'from verbs._cli import Cli\nfrom package import run\ncli = Cli({"run": (None, run)})\n',
        ),
    ],
)
def test_cleanup_keeps_published_help_and_schema_text(repo: Repo, source: str, reader: str) -> None:
    repo.write("package.py", source)
    repo.write("reader.py", reader)
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert (repo.root / "package.py").read_text() == source
    assert not comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)


@pytest.mark.parametrize(
    "source",
    [
        'from external import decorate\n@decorate\ndef run():\n    """Published usage."""\n    return 1\n',
        'from external import Model\nclass Query(Model):\n    """Published usage."""\n    value: str\n',
    ],
)
def test_unknown_consumers_keep_the_original_ban_rules(repo: Repo, source: str) -> None:
    repo.write("package.py", source)
    hits = comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)
    assert [hit.rule for hit in hits] == ["py-no-docstring"]
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert "Published usage." not in (repo.root / "package.py").read_text()


def test_ast_equality_without_docstrings_does_not_prove_published_help_equal(repo: Repo) -> None:
    source = 'def run():\n    """Published usage."""\n    return 1\n'
    repo.write("package.py", source)
    repo.write("reader.py", "from package import run\nprint(run.__doc__)\n")
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    after = (repo.root / "package.py").read_text()
    old_tree, new_tree = ast.parse(source), ast.parse(after)
    old_function, new_function = old_tree.body[0], new_tree.body[0]
    assert isinstance(old_function, ast.FunctionDef)
    assert isinstance(new_function, ast.FunctionDef)
    old_help, new_help = ast.get_docstring(old_function), ast.get_docstring(new_function)
    for function in (old_function, new_function):
        if ast.get_docstring(function) is not None:
            function.body.pop(0)
    assert ast.dump(old_tree) == ast.dump(new_tree)
    assert new_help == old_help


def test_published_usage_is_not_required_to_be_rewritten_in_imperative_mood(repo: Repo) -> None:
    repo.write("ruff.toml", '[lint]\nselect = ["D401"]\n')
    repo.write("package.py", 'def run():\n    """Returns the published usage."""\n    return 1\n')
    repo.write("reader.py", "from package import run\nprint(run.__doc__)\n")
    found = findings.ruff(repo.root, repo.root, ["package.py"])
    assert not found.failed
    assert not found.lines
    repo.write("reader.py", "")
    assert ("ruff:D401", "package.py") in findings.ruff(repo.root, repo.root, ["package.py"]).lines


@pytest.mark.parametrize(
    ("rule", "text"),
    [("D400", '"""Published usage"""'), ("D210", '""" Published usage. """'), ("D200", '"""\n    Published usage.\n    """')],
)
@pytest.mark.parametrize("surface", ["adoption", "changed-files"])
def test_lint_autofix_preserves_consumed_text_verbatim(repo: Repo, rule: str, text: str, surface: str) -> None:
    repo.write("ruff.toml", f'[lint]\nselect = ["{rule}"]\n')
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    path = repo.write("package.py", f"def run():\n    {text}\n    return 1\n")
    repo.write("reader.py", "from package import run\nprint(run.__doc__)\n")
    before_function = ast.parse(path.read_text()).body[0]
    assert isinstance(before_function, ast.FunctionDef)
    before = ast.get_docstring(before_function, clean=False)
    if surface == "adoption":
        refusal = pytest.raises(ValueError, match="restored files whose consumed docstrings changed") if rule == "D210" else nullcontext()
        with refusal:
            python_cleanup.fix(repo.root, ["package.py"])
    else:
        assert gate_fix.fix(repo.root) == (1 if rule == "D210" else 0)
    after_function = ast.parse(path.read_text()).body[0]
    assert isinstance(after_function, ast.FunctionDef)
    assert ast.get_docstring(after_function, clean=False) == before


def test_a_reader_does_not_exempt_unconsumed_text_or_comments(repo: Repo) -> None:
    repo.write("package.py", 'def run():\n    """Published usage."""\n    return 1\n')
    repo.write("unused.py", '# explanation\ndef unused():\n    """Unused prose."""\n    return 2\n')
    repo.write("reader.py", "from package import run\nprint(run.__doc__)\n")
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert (repo.root / "unused.py").read_text() == "def unused():\n    return 2\n"
    assert '"""Published usage."""' in (repo.root / "package.py").read_text()


@pytest.mark.parametrize(
    "reader", ["", "from external import register\nimport package\nregister(package)\n", "broken (\n", "print(missing.__doc__)\n"]
)
def test_unresolved_readers_and_exports_do_not_exempt_unrelated_text(repo: Repo, reader: str) -> None:
    repo.write("src/package/api.py", 'def run():\n    """Returns a result."""\n    return 1\n')
    repo.write("reader.py", reader)
    hits = comment_ban.scan(repo.root, comment_sources.code(repo.root), records_published=True)
    assert [h.rule for h in hits] == ["py-no-docstring"]


def _public_values(path: Path) -> tuple[object, ...]:
    spec = importlib.util.spec_from_file_location("consumed_help", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module.__name__] = module
    try:
        spec.loader.exec_module(module)
        return module.run.__doc__, module.parser.format_help(), module.Query.model_json_schema()
    finally:
        del sys.modules[module.__name__]


def test_cleanup_preserves_actual_argparse_help_and_pydantic_schema(repo: Repo) -> None:
    source = (
        "import argparse\nfrom pydantic import BaseModel, ConfigDict\n\n"
        'def run():\n    """Returns the published usage."""\n    return 1\n\n'
        'parser = argparse.ArgumentParser(prog="example", description=run.__doc__)\n\n'
        'class Query(BaseModel):\n    """A published query."""\n'
        "    model_config = ConfigDict(use_attribute_docstrings=True)\n"
        '    value: str\n    """The exact field description."""\n'
    )
    path = repo.write("a.py", source)
    before = _public_values(path)
    assert "Returns the published usage." in str(before[1])
    assert "The exact field description." in str(before[2])
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert _public_values(path) == before


@pytest.mark.parametrize("settings", ["", "    model_config = ConfigDict(use_attribute_docstrings=False)\n"])
def test_field_prose_that_the_model_does_not_consume_is_still_removed(repo: Repo, settings: str) -> None:
    repo.write(
        "a.py",
        f'from pydantic import BaseModel, ConfigDict\nclass Query(BaseModel):\n{settings}    value: str\n    """Unused prose."""\n',
    )
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    assert "Unused prose." not in (repo.root / "a.py").read_text()
