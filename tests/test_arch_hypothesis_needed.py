"""A public function that calls for a property test has a Hypothesis test (bead shelf-i8bj).

The finders and the hint for the AI live in `any-predictable`; this file owns the shelf's rows. A hit is a public module-level
function that a finder (P1 a loop, P2 related numbers, P3 a round-trip pair, P4 a normaliser, P5 a parser, P6 a collection
transform, P7 a division) picks and that no test of its own package tests with Hypothesis's `given` (pytest-bdd's `given`
does not count). Row key `path:function#CODE`. `debt:` the property test is owed (the failure text names it); `outcome:` the
function cannot be a property (no free input), with the reason.

The rows below are the 2026-12-02 baseline: every function that needed a test and had none. A new function joins none of them.
"""

from __future__ import annotations

from pathlib import Path

from any_arch import check, rows
from any_predictable import rule

from tests.arch_keys import DEBT_UNTIL

_ROOT = Path(__file__).resolve().parent.parent
_DEBT = "debt: no Hypothesis test yet; the failure text names the property to try"

NEEDS_A_PROPERTY = rule(
    _ROOT,
    {
        **rows(
            _DEBT,
            "packages/a2effect/src/a2effect/errors.py:codes#P1",
        ),
        **rows(
            _DEBT,
            "packages/any-agent/src/any_agent/activity.py:decode#P5",
            "packages/any-agent/src/any_agent/activity.py:encode#P3",
            "packages/any-agent/src/any_agent/answer.py:decode_answer#P5",
        ),
        **rows(
            _DEBT,
            "packages/any-disk/src/any_disk/__init__.py:verdict#P2",
        ),
        **rows(
            _DEBT,
            "packages/any-failure-fp/src/any_failure_fp/history.py:seen_within#P2",
            "packages/any-failure-fp/src/any_failure_fp/history.py:trip#P2",
        ),
        **rows(
            _DEBT,
            "packages/any-file/src/any_file/_names.py:slugify#P4",
        ),
        **rows(
            _DEBT,
            "packages/any-frontmatter/src/any_frontmatter/document.py:parse#P5",
        ),
        **rows(
            _DEBT,
            "packages/any-markdown/src/any_markdown/_lines.py:line_starts#P1",
            "packages/any-markdown/src/any_markdown/chunks.py:chunk#P1",
            "packages/any-markdown/src/any_markdown/chunks.py:chunk#P6",
            "packages/any-markdown/src/any_markdown/sections.py:find#P1",
            "packages/any-markdown/src/any_markdown/sections.py:github_outline#P1",
            "packages/any-markdown/src/any_markdown/sections.py:github_slug#P4",
            "packages/any-markdown/src/any_markdown/sections.py:line_parts#P1",
            "packages/any-markdown/src/any_markdown/sections.py:outline#P1",
            "packages/any-markdown/src/any_markdown/sections.py:slug#P4",
        ),
        **rows(
            _DEBT,
            "packages/any-net/src/any_net/probe.py:view#P2",
        ),
        **rows(
            _DEBT,
            "packages/any-predictable/src/any_predictable/exhaustive.py:chains#P1",
            "packages/any-predictable/src/any_predictable/finders.py:context#P1",
            "packages/any-predictable/src/any_predictable/finders.py:hits#P1",
            "packages/any-predictable/src/any_predictable/finders.py:is_impure#P1",
        ),
        **rows(
            _DEBT,
            "packages/any-proc/src/any_proc/run.py:parse_result#P5",
        ),
        **rows(
            _DEBT,
            "packages/any-shell-policy/src/any_shell_policy/command.py:strip_wrappers#P1",
            "packages/any-shell-policy/src/any_shell_policy/lex.py:lex#P1",
        ),
        **rows(
            _DEBT,
            "packages/any-speech/src/any_speech/adapters/sherpa_embed.py:decode_f32#P2",
            "packages/any-speech/src/any_speech/guard.py:check_peak#P2",
            "packages/any-speech/src/any_speech/take.py:onset_level#P7",
            "packages/any-speech/src/any_speech/take.py:seed_of#P7",
        ),
        **rows(
            _DEBT,
            "packages/anyllm/src/anyllm/accounting.py:anthropic_cost_usd#P2",
            "packages/anyllm/src/anyllm/accounting.py:anthropic_cost_usd#P7",
        ),
        **rows(
            _DEBT,
            "packages/blueprint/src/blueprint/names.py:canonical_name#P4",
            "packages/blueprint/src/blueprint/node_gate.py:inputs_folder#P4",
            "packages/blueprint/src/blueprint/plugins.py:requires_closure#P1",
            "packages/blueprint/src/blueprint/recipes/check_godot.py:depth_delta#P1",
        ),
        **rows(
            _DEBT,
            "packages/content-extract/src/content_extract/__init__.py:parse_metadata#P5",
        ),
        **rows(
            _DEBT,
            "packages/coupling-report/src/coupling_report/scc.py:components#P1",
            "packages/coupling-report/src/coupling_report/scc.py:cycles#P1",
        ),
        **rows(
            _DEBT,
            "packages/due-schedule/src/due_schedule/__init__.py:parse_interval#P5",
        ),
        **rows(
            _DEBT,
            "packages/fts-query/src/fts_query/__init__.py:parse#P5",
        ),
        **rows(
            _DEBT,
            "packages/gate-runner/src/gate_runner/cli.py:parse_plan#P5",
            "packages/gate-runner/src/gate_runner/plan.py:too_wide#P2",
            "packages/gate-runner/src/gate_runner/plan.py:workers#P7",
            "packages/gate-runner/src/gate_runner/reads.py:opaque_commands#P1",
        ),
        **rows(
            _DEBT,
            "packages/gate-runner-python/src/gate_runner_python/select.py:affected_packages#P1",
            "packages/gate-runner-python/src/gate_runner_python/select.py:reach#P1",
        ),
        **rows(
            _DEBT,
            "packages/git-porcelain/src/git_porcelain/fake_flow.py:continue_rebase#P1",
            "packages/git-porcelain/src/git_porcelain/fake_flow.py:start_rebase#P1",
            "packages/git-porcelain/src/git_porcelain/fake_merge.py:merge_text#P1",
            "packages/git-porcelain/src/git_porcelain/fake_merge.py:merge_text#P6",
            "packages/git-porcelain/src/git_porcelain/fake_merge.py:merge_trees#P1",
            "packages/git-porcelain/src/git_porcelain/fake_merge.py:replay_list#P1",
            "packages/git-porcelain/src/git_porcelain/fake_store.py:ancestors#P1",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_cat_file_batch#P5",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_config_origin#P5",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_diff#P1",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_diff#P5",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_status#P1",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_status#P5",
            "packages/git-porcelain/src/git_porcelain/real_parse.py:parse_worktrees#P5",
            "packages/git-porcelain/src/git_porcelain/real_reads.py:is_read#P1",
        ),
        **rows(
            _DEBT,
            "packages/json-in-html/src/json_in_html/__init__.py:parse_json_response#P5",
        ),
        **rows(
            _DEBT,
            "packages/llm-wobble/src/llm_wobble/__init__.py:parse_list_with_policy#P5",
            "packages/llm-wobble/src/llm_wobble/__init__.py:parse_with_policy#P5",
            "packages/llm-wobble/src/llm_wobble/__init__.py:strip_all_fenced_blocks#P4",
        ),
        **rows(
            _DEBT,
            "packages/mcp-arg-errors/src/mcp_arg_errors/__init__.py:argument_fault#P1",
        ),
        **rows(
            _DEBT,
            "packages/mcp-bridge/src/mcp_bridge/__init__.py:refused#P1",
        ),
        **rows(
            _DEBT,
            "packages/mcp-http/src/mcp_http/_problem.py:classify#P1",
            "packages/mcp-http/src/mcp_http/testing_query.py:encode_query#P3",
        ),
        **rows(
            _DEBT,
            "packages/mutation-prune/src/mutation_prune/selection.py:greedy_cover#P1",
        ),
        **rows(
            _DEBT,
            "packages/record-mine/src/record_mine/detector.py:extract_records#P1",
            "packages/record-mine/src/record_mine/detector.py:extract_records#P5",
        ),
        **rows(
            _DEBT,
            "packages/sqlite-sidecar/src/sqlite_sidecar/__init__.py:to_text#P3",
        ),
        **rows(
            _DEBT,
            "packages/stream-proc/src/stream_proc/procfs.py:descendants#P1",
            "packages/stream-proc/src/stream_proc/procmac.py:child_pids#P1",
            "packages/stream-proc/src/stream_proc/procmac.py:descendants#P1",
        ),
        **rows(
            _DEBT,
            "packages/test-lineage/src/test_lineage/shape.py:functions#P1",
        ),
        **rows(
            _DEBT,
            "packages/yaml-merge/src/yaml_merge/two_way.py:merge_into#P6",
        ),
    },
    debt_until=DEBT_UNTIL,
)


def test_every_function_that_needs_a_property_has_one_except_the_rows() -> None:
    check(NEEDS_A_PROPERTY, _ROOT)
