# Structure report

> **Static, an upper bound.** Every number here comes from static import statements (lazy and TYPE_CHECKING imports included; importlib, string plugin names and files loaded by path are invisible). Static closure is an upper bound on what runs, never a test-selection key: measure reach by coverage before using any of it to choose tests. Slice names and layers are the folder structure, not a judgement.

Packages: a2effect, any_agent, any_arch, any_breaker, any_browser, any_clock, any_contract, any_disk, any_failure_fp, any_file, any_frontmatter, any_gate, any_gate_python, any_json_doc, any_knowledge, any_lease, any_local_service, any_mailbox, any_markdown, any_net, any_path_glob, any_pipeline, any_plugin_cache, any_proc, any_recorded_fixture, any_shell_policy, any_speech, coupling_report, any_supervise, any_ttl_cache, any_versioned, any_work, any_yaml, anyembed, anyllm, app_dirs, argparse_mcp, asgi_token_gate, async_scope, atomic_io, bdd_tags, beads_client, blueprint, browser_cookies, child_env, content_digest, content_extract, convert_md, dir_trust, dom_schema, duckdb_sidecar, due_schedule, event_bus, fts_query, git_porcelain, html_fragment, http_cache, http_fetch, json_in_html, json_match, jsonl_log, launchd_agent, lean_wire, llm_cache, llm_wobble, managed_region, mcp_app, mcp_arg_errors, mcp_bridge, mcp_call, mcp_clients, mcp_feedback, mcp_result_wire, mcp_steps, page_tsv, partial_time, path_pattern, plugin_surface, process_lock, py_symbols, record_mine, settings_base, shelf_vendor, sqlite_resource, sqlite_sidecar, sqlite_store, static_page_check, stream_proc, task_spec, test_reach, timefmt, verb_cli, yaml_merge · schema 1 · 537 modules · 1216 import statements · 482 test files scanned (basis: static)

| clot | found |
|---|---|
| cycles between modules | 7 |
| cycles between folders (units under one parent) | 3 |
| fan-in hubs | 21 |
| flat prefix groups (subpackage candidates) | 5 |
| composition roots | 0 |
| drafted import-linter contracts with offenders | 49 |

## Cycles between folders

- `blueprint`: 22 units (cluster, 167 statements): `blueprint.__main__`, `blueprint.checkpoints`, `blueprint.concerns`, `blueprint.facts`, `blueprint.gate_*`, `blueprint.guard`, `blueprint.hook_config`, `blueprint.images_gate`, `blueprint.init`, `blueprint.model`, `blueprint.node_gate`, `blueprint.owners`, `blueprint.plan`, `blueprint.preset`, `blueprint.profile`, `blueprint.projects`, `blueprint.relay`, `blueprint.render`, `blueprint.report`, `blueprint.ruff_rules`, `blueprint.runner`, `blueprint.unit_runner`
- `any_gate`: 2 units (mutual, 2 statements): `any_gate.recap`, `any_gate.steps`
- `convert_md`: 2 units (mutual, 2 statements): `convert_md.engines`, `convert_md.html`

## Cycles between modules

- 13 modules (cluster): `git_porcelain.real`, `git_porcelain.real_cache`, `git_porcelain.real_capture`, `git_porcelain.real_checkout`, `git_porcelain.real_commands`, `git_porcelain.real_merge` …
- 5 modules (cluster): `any_agent.vendors`, `any_agent.vendors.anthropic`, `any_agent.vendors.common`, `any_agent.vendors.openai`, `any_agent.vendors.xai`
- 5 modules (cluster): `blueprint.concerns.secrets.secrets`, `blueprint.concerns.stacks.cli_parse`, `blueprint.facts`, `blueprint.model`, `blueprint.profile`
- 2 modules (mutual): `any_gate.recap`, `any_gate.steps`
- 2 modules (mutual): `convert_md.engines`, `convert_md.html`
- 2 modules (mutual): `jsonl_log`, `jsonl_log._held`
- 2 modules (mutual): `verb_cli`, `verb_cli.verbs`

## Fan-in hubs

- `blueprint.model`: imported by 15 sibling units (imports 2)
- `atomic_io`: imported by 12 sibling units (imports 0)
- `content_digest`: imported by 12 sibling units (imports 0)
- `any_agent._json`: imported by 11 sibling units (imports 0)
- `child_env`: imported by 10 sibling units (imports 0)
- `any_speech.format`: imported by 8 sibling units (imports 0)
- `blueprint.profile`: imported by 8 sibling units (imports 5)
- `stream_proc`: imported by 8 sibling units (imports 1)
- `git_porcelain.api`: imported by 7 sibling units (imports 2)
- `git_porcelain.errors`: imported by 7 sibling units (imports 2)
- … and 11 more (see the JSON)

## Flat prefix groups

- `any_agent.harnesses.codex_*`: 3 modules → candidate package `any_agent.harnesses.codex`
- `blueprint.concerns.gate.gate_*`: 12 modules → candidate package `blueprint.concerns.gate.gate`
- `blueprint.gate_*`: 5 modules → candidate package `blueprint.gate`
- `git_porcelain.fake_*`: 19 modules → candidate package `git_porcelain.fake`
- `git_porcelain.real_*`: 22 modules → candidate package `git_porcelain.real`

## Drafted contracts

- `independence` over `blueprint`: 196 imports flagged
- `independence` over `(roots)`: 140 imports flagged
- `independence` over `git_porcelain`: 129 imports flagged
- `independence` over `any_speech`: 51 imports flagged
- `independence` over `any_agent`: 46 imports flagged
- `independence` over `any_gate`: 39 imports flagged
- `independence` over `anyllm`: 30 imports flagged
- `independence` over `stream_proc`: 25 imports flagged
- `layers` over `blueprint`: 16 imports flagged
- `independence` over `coupling_report`: 15 imports flagged
- … and 39 more (see the JSON)
