"""Approved snapshot edits preserve every byte outside selected TOML string tokens."""

from __future__ import annotations

import copy
import signal
import tomllib
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from blueprint import toml_spans
from blueprint.errors import BlueprintError
from blueprint.migration import Entry
from blueprint.secret_scan import ScanError
from blueprint.snapshot_patch import Edit, KeyEdit, PatchError, edits_from_entries, patch
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from types import FrameType

OLD = "blueprint-v0.43.4"
NEW = "blueprint-v0.43.10"
TABLE = ("tool", "uv", "sources", "any-agent")


def test_backend_snapshot_preserves_all_unapproved_byte_ranges() -> None:
    lines = [f"# café snapshot {OLD}", "[tool.uv.sources]"]
    spans: list[tuple[int, int]] = []
    edits = []
    for index in range(49):
        name = f"any-source-{index}"
        gap = " " * (index % 4)
        line = (
            f'{name}{gap}= {{ git = "https://github.com/yoselabs/shelf", '
            f'tag{gap}= "{OLD}", subdirectory = "packages/{name}" }} # keep {index}'
        )
        start = len(("\r\n".join(lines) + "\r\n").encode()) + line.index(f'"{OLD}"')
        spans.append((start, start + len(f'"{OLD}"')))
        lines.append(line)
        edits.append(Edit(("tool", "uv", "sources", name), "tag", OLD, NEW))
    lines.extend(
        [
            f'foreign = {{ git = "https://example.org/foreign", tag = "{OLD}" }}',
            "[tool.x]",
            f'array = ["{OLD}", "雪"] # {OLD}',
            'custom = { tag = "untouched", enabled = true }',
            "",
        ]
    )
    text = "\r\n".join(lines)
    result = patch(text, edits)
    original_bytes, result_bytes = text.encode(), result.encode()
    previous_old = previous_new = 0
    for start, end in spans:
        new_start = previous_new + start - previous_old
        assert original_bytes[previous_old:start] == result_bytes[previous_new:new_start]
        replacement = f'"{NEW}"'.encode()
        assert result_bytes[new_start : new_start + len(replacement)] == replacement
        previous_old, previous_new = end, new_start + len(replacement)
    assert original_bytes[previous_old:] == result_bytes[previous_new:]
    assert len(spans) == result.count(f'"{NEW}"') == 49
    expected = copy.deepcopy(tomllib.loads(text))
    for index in range(49):
        expected["tool"]["uv"]["sources"][f"any-source-{index}"]["tag"] = NEW
    assert tomllib.loads(result) == expected
    assert patch(text, ()) is text
    with pytest.raises(PatchError, match=r"expected.*blueprint-v0.43.4.*found.*blueprint-v0.43.10"):
        patch(result, edits)


@pytest.mark.parametrize(
    "text",
    [
        '[tool.uv.sources.any-agent]\ntag = "old"\n',
        "[tool.uv.sources]\nany-agent = {tag = 'old'}\n",
        'tool.uv.sources.any-agent.tag = "old"\n',
        '[tool.uv]\nsources.any-agent = { tag = "old" }\n',
        '["tool".uv.sources."any-agent"]\n"tag" = "old"\n',
    ],
)
def test_table_inline_and_dotted_forms(text: str) -> None:
    assert patch(text, [Edit(TABLE, "tag", "old", "new")]) == text.replace("old", "new")


def test_nested_arrays_multiline_strings_and_unicode_are_untouched() -> None:
    text = (
        """[tool.x]
values = [
  { tag = "old", nested = ["雪", "old"] }, # tag = "old"
  """
        "'''[tool.uv.sources.any-agent]\ntag = 'old' '''"
        ''' ,
  """escaped \\" and closing quotes """"",
]
[tool.uv.sources]
any-agent = { git = "雪", tag = "old", extras = [
 "雪", "old", # old
] }
'''
    )
    assert patch(text, [Edit(TABLE, "tag", "old", "new")]) == text.replace('tag = "old", extras', 'tag = "new", extras')


@pytest.mark.parametrize(
    ("text", "edits", "message"),
    [
        ('[tool.uv.sources.any-agent]\ntag = "wrong"', [Edit(TABLE, "tag", "old", "new")], "expected.*old.*found.*wrong"),
        ('[tool.uv.sources.any-agent]\ntag = "old"', [Edit(TABLE, "tag", "old", "new")] * 2, "duplicate"),
        ('[tool.x]\ntag = "old"', [Edit(TABLE, "tag", "old", "new")], "0.*span"),
        ("[tool.uv.sources.any-agent]\ntag = 123", [Edit(TABLE, "tag", "old", "new")], "span"),
        ('[tool.uv.sources.any-agent]\ntag = "old"\ntag = "old"', [], "malformed"),
        ('tag = "unterminated', [], "malformed"),
        (
            '[[tool.uv.sources.any-agent]]\ntag = "old"\n[[tool.uv.sources.any-agent]]\ntag = "old"',
            [Edit(TABLE, "tag", "old", "new")],
            "2.*span",
        ),
        ('[[tool.uv.sources.any-agent]]\ntag = "old"', [Edit(TABLE, "tag", "old", "new")], "table"),
    ],
)
def test_invalid_requests_fail_loudly(text: str, edits: list[Edit], message: str) -> None:
    with pytest.raises(PatchError, match=message):
        patch(text, edits)


def test_mismatch_names_the_selector() -> None:
    with pytest.raises(PatchError, match=r"tool\.uv\.sources\.any-agent\.tag"):
        patch('[tool.uv.sources.any-agent]\ntag = "wrong"', [Edit(TABLE, "tag", "old", "new")])


@pytest.mark.parametrize("token", ['"o\\u006cd"', "'''old'''", '"""old"""', "'old'"])
def test_string_values_are_decoded_and_replacements_are_toml_strings(token: str) -> None:
    text = f"[tool.uv.sources.any-agent]\ntag = {token}\n"
    after = '雪\n"quoted" \\ path\t\x01\x7f'
    result = patch(text, [Edit(TABLE, "tag", "old", after)])
    assert tomllib.loads(result)["tool"]["uv"]["sources"]["any-agent"]["tag"] == after
    assert result.startswith("[tool.uv.sources.any-agent]\ntag = ")
    assert result.endswith("\n")


@pytest.mark.parametrize("token", ['"o\\u006cd"', "'''old'''", '"old"'])
def test_no_op_edits_are_refused_without_normalizing_tokens(token: str) -> None:
    text = f"[tool.uv.sources.any-agent]\ntag = {token}\n"
    with pytest.raises(PatchError, match="no-op"):
        patch(text, [Edit(TABLE, "tag", "old", "old")])


def test_surrogate_replacement_is_refused_as_a_patch_error() -> None:
    text = '[tool.uv.sources.any-agent]\ntag = "old"\n'
    with pytest.raises(PatchError, match="UTF-8"):
        patch(text, [Edit(TABLE, "tag", "old", "\ud800")])


def test_bom_is_refused_even_without_edits() -> None:
    with pytest.raises(PatchError, match="malformed TOML"):
        patch('\ufeff[tool.uv.sources.any-agent]\ntag = "old"', ())


def test_literal_trailing_backslash_and_empty_strings_before_target_are_untouched() -> None:
    text = '[tool.x]\npath = \'C:\\\'\nempty = ["",""]\n[tool.uv.sources.any-agent]\ntag = "old"\n'
    assert patch(text, [Edit(TABLE, "tag", "old", "new")]) == text.replace('"old"', '"new"')


def test_empty_quoted_target_is_a_complete_string_token() -> None:
    text = '[tool.uv.sources.any-agent]\ntag="" # keep\n'
    assert patch(text, [Edit(TABLE, "tag", "", "雪")]) == text.replace('""', '"雪"')


@pytest.mark.parametrize("token", ["'''old'''", '"""old"""'])
def test_triple_quoted_values_collapse_to_single_line_tokens(token: str) -> None:
    text = f"[tool.uv.sources.any-agent]\ntag = {token}\n"
    result = patch(text, [Edit(TABLE, "tag", "old", "new\nline")])
    assert result == '[tool.uv.sources.any-agent]\ntag = "new\\nline"\n'


def test_blueprint_errors_keep_builtin_catch_compatibility() -> None:
    assert issubclass(PatchError, BlueprintError)
    assert issubclass(PatchError, ValueError)
    assert issubclass(ScanError, BlueprintError)
    assert issubclass(ScanError, RuntimeError)


def test_deterministic_layout_variations() -> None:
    state = 37
    for _ in range(80):
        # A fixed linear congruential sequence makes layout fuzzing repeatable without a dependency.
        state = (1664525 * state + 1013904223) % 2**32
        gap = ["", " ", "\t", "  "][state % 4]
        prefix = ["", "# tag = 'old'\n", "\n\n# 雪\n"][(state >> 4) % 3]
        suffix = ["", " # old", "\t# { tag = 'old' }"][(state >> 8) % 3]
        text, selector = snapshot_layout(gap=gap, prefix=prefix, suffix=suffix, form="inline", package="any-agent", newline="\n")
        edits = edits_from_entries([replace(entry(), selector=selector)])
        assert patch(text, edits) == text.replace(OLD, NEW)


def snapshot_layout(*, gap: str, prefix: str, suffix: str, form: str, package: str, newline: str) -> tuple[str, str]:
    selector = f"tool.uv.sources.{package}.tag"
    if form == "inline":
        text = f'{prefix}[tool.uv.sources]\n{prefix}{package}{gap}={gap}{{tag{gap}={gap}"{OLD}"}}{suffix}\n'
    elif form == "subtable":
        text = f'{prefix}[tool.uv.sources.{package}]\n{prefix}tag{gap}={gap}"{OLD}"{suffix}\n'
    else:
        text = f'{prefix}{selector}{gap}={gap}"{OLD}"{suffix}\n'
    return text.replace("\n", newline), selector


@settings(derandomize=True, max_examples=60, deadline=None)
@given(
    st.builds(
        snapshot_layout,
        gap=st.sampled_from(["", " ", "\t", "  "]),
        prefix=st.sampled_from(["", "# tag = 'old'\n", "\n\n# 雪\n"]),
        suffix=st.sampled_from(["", " # old", "\t# { tag = 'old' }"]),
        form=st.sampled_from(["inline", "subtable", "dotted"]),
        package=st.sampled_from(["any-agent", '"雪.agent"', '"any.agent"']),
        newline=st.sampled_from(["\n", "\r\n"]),
    )
)
def test_generated_valid_documents_always_patch(document: tuple[str, str]) -> None:
    text, selector = document
    edits = edits_from_entries([replace(entry(), selector=selector)])
    result = patch(text, edits)
    assert result == text.replace(OLD, NEW)
    assert tomllib.loads(result) == tomllib.loads(text.replace(OLD, NEW))


def entry() -> Entry:
    return Entry(
        "pin",
        "backend",
        "dependency",
        "backend/pyproject.toml",
        "tool.uv.sources.any-agent.tag",
        OLD,
        NEW,
        "snapshot",
        True,
        "backend/snapshot",
        "ready",
    )


def test_entries_become_edits_without_io_or_implicit_approval() -> None:
    assert edits_from_entries([entry()]) == (Edit(TABLE, "tag", OLD, NEW),)
    assert edits_from_entries([]) == ()


def test_quoted_selector_components_are_unambiguous() -> None:
    proposal = replace(entry(), selector='tool.uv.sources."any.agent".tag')
    edits = edits_from_entries([proposal])
    text = f'[tool.uv.sources]\n"any.agent" = {{tag = "{OLD}"}}\n'
    assert edits == (Edit(("tool", "uv", "sources", "any.agent"), "tag", OLD, NEW),)
    assert patch(text, edits) == text.replace(OLD, NEW)


@settings(derandomize=True, max_examples=60, deadline=None)
@given(st.one_of(st.text(max_size=80), st.sampled_from(["tool.uv.sources.any-agent.tag", 'tool.uv.sources."雪.agent".tag'])))
def test_arbitrary_entry_selectors_terminate_and_either_refuse_or_patch(selector: str) -> None:
    def timed_out(signum: int, frame: FrameType | None) -> None:
        message = "TOML selector parsing exceeded its hard timeout"
        raise TimeoutError(message)

    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.setitimer(signal.ITIMER_REAL, 5)
    try:
        try:
            edits = edits_from_entries([replace(entry(), selector=selector)])
        except PatchError:
            return
        text = f'{selector} = "{OLD}"\n'
        assert patch(text, edits) == f'{selector} = "{NEW}"\n'
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def test_unrelated_toml_nan_does_not_invalidate_semantic_verification() -> None:
    text = '[tool.x]\nnumber = nan\nnested = [nan, {n = nan}]\n[tool.uv.sources.any-agent]\ntag = "old"'
    assert patch(text, [Edit(TABLE, "tag", "old", "new")]) == text.replace('"old"', '"new"')


@pytest.mark.parametrize(
    "changed",
    [
        replace(entry(), status="blocked"),
        replace(entry(), status="informational"),
        replace(entry(), before=None),
        replace(entry(), after=None),
        replace(entry(), selector="tag"),
        replace(entry(), selector="tool.uv..tag"),
        replace(entry(), selector="tool.uv.tag = 1"),
        replace(entry(), kind="runtime"),
    ],
)
def test_entry_conversion_refuses_unsupported_entries(changed: Entry) -> None:
    with pytest.raises(PatchError):
        edits_from_entries([changed])


def test_array_elements_are_addressed_by_index_and_neighbours_stay_byte_identical() -> None:
    text = '[tool.uv]\noverride-dependencies = [\n    "a @ x@1",  # keep\n    "b @ x@1",\n    {requirement = "c"},\n    "d @ x@1",\n]\n'
    edits = edits_from_entries([replace(entry(), selector="tool.uv.override-dependencies[3]", before="d @ x@1", after="d @ x@2")])
    assert edits == (Edit(("tool", "uv", "override-dependencies"), 3, "d @ x@1", "d @ x@2"),)
    assert patch(text, edits) == text.replace('"d @ x@1"', '"d @ x@2"')


@pytest.mark.parametrize("selector", ["tool.uv.override-dependencies[x]", "tool.uv.override-dependencies[0", "[0]", "a[0]b"])
def test_malformed_index_selectors_are_refused(selector: str) -> None:
    with pytest.raises(PatchError):
        edits_from_entries([replace(entry(), selector=selector)])


def test_a_stale_array_element_is_refused() -> None:
    text = 'a = ["x", "y"]\n'
    with pytest.raises(PatchError, match="expected"):
        patch(text, [Edit(("a",), 1, "x", "z")])


_SOURCES = ("tool", "uv", "sources")
_KEY = KeyEdit(_SOURCES, "old-name", "old-name", "new-name")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            '[tool.uv.sources]\nold-name = { git = "g" } # keep\nother = 1\n',
            '[tool.uv.sources]\nnew-name = { git = "g" } # keep\nother = 1\n',
        ),
        (
            '[tool.uv.sources.old-name]\ngit = "g"\n[tool.uv.sources.old-name.x]\ny = 1\n',
            '[tool.uv.sources.new-name]\ngit = "g"\n[tool.uv.sources.new-name.x]\ny = 1\n',
        ),
        ('[tool.uv]\nsources.old-name.git = "g"\n', '[tool.uv]\nsources.new-name.git = "g"\n'),
        ('[tool.uv.sources]\n"old-name" = { git = "g" }\n', '[tool.uv.sources]\n"new-name" = { git = "g" }\n'),
    ],
    ids=["inline-entry", "header-and-subheader", "dotted-key", "quoted-key"],
)
def test_a_key_rename_changes_every_token_that_spells_the_key_and_no_other_byte(text: str, expected: str) -> None:
    assert patch(text, [_KEY]) == expected


def test_a_key_rename_follows_the_value_edits_that_name_the_old_key() -> None:
    text = '[tool.uv.sources]\nold-name = { git = "g", tag = "v1" }\n'
    value = Edit((*_SOURCES, "old-name"), "tag", "v1", "v2")
    assert patch(text, [_KEY, value]) == '[tool.uv.sources]\nnew-name = { git = "g", tag = "v2" }\n'


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("[tool.uv.sources]\nnew-name = 1\nold-name = 2\n", "already exists"),
        ("[tool.uv.sources]\nother = 2\n", "no table with the key"),
    ],
    ids=["collision", "absent"],
)
def test_a_key_rename_that_would_collide_or_find_nothing_is_refused(text: str, why: str) -> None:
    with pytest.raises(PatchError, match=why):
        patch(text, [_KEY])


def test_an_entry_that_names_a_source_key_converts_to_a_key_rename() -> None:
    renamed = replace(entry(), selector="tool.uv.sources.old-name", before="old-name", after="new-name")
    assert edits_from_entries([renamed]) == (_KEY,)


_TOML_CHARS = st.sampled_from(list("\"'\\#[]{}=.,\n \tab1"))


@given(st.text(alphabet=_TOML_CHARS, max_size=40))
def test_lexing_returns_ordered_tokens_or_refuses_for_any_text(text: str) -> None:
    try:
        tokens = toml_spans.lex(text)
    except PatchError:
        return
    assert tokens[-1].kind == "end"
    assert [t.start for t in tokens] == sorted(t.start for t in tokens)
    assert all(0 <= t.start <= t.end <= len(text) for t in tokens)


@given(st.sampled_from(['"', "'"]), st.text(alphabet=_TOML_CHARS, max_size=30))
def test_a_string_ends_after_its_start_or_is_refused_for_any_text(quote: str, rest: str) -> None:
    text = quote + rest
    try:
        end = toml_spans.string_end(text, 0)
    except PatchError:
        return
    assert 1 < end <= len(text)
