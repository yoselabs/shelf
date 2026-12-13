# a2kay blueprint 0.43.4 → 0.43.7 experiment

Experiment date: 2026-12-13. Throwaway clone: `/private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay`.
HEAD and origin/main both started at `74799311fc445a066f444d92059061acdf4abdf6`; initial git status was clean.
No commits, branches, worktrees, merges, resets, stashes, tags or pushes were performed. No delegation. No credential files were opened. No sandbox denial occurred. No mise trust/install or direct mise command was run; the first requested uv invocation encountered its existing mise shim and failed. All installations/downloads were through uv. The owner's ~/Workspaces/a2kay was untouched.
The requested report is the sole output written outside the throwaway clone.

## Result and measured cost

"Bump pin and run" worked for the requested non-audit blueprint check after two environment adjustments: use standalone uv instead of the mise shim, and select `backend` as the Python project.
Baseline: exit 0, 130 rows = 111 passing + 19 not applicable, no notices/problems.
After upgrade: exit 0, the same 130 rows and verdicts, no notices/problems. New red rows: **none**; remediation classes auto/agent/owner: 0/0/0. No row was added or changed verdict.
`blueprint gate render` exited 0 silently, made no tracked changes, and did not request init. `blueprint init` was therefore not run.
Installed versions verified: blueprint 0.43.7, gate-runner 0.14.0, gate-runner-python 0.4.1.

The 6 substantive command durations sum to **89 seconds** (baseline sync/check + upgrade lock/sync/render/check); the upgrade portion alone is **77 seconds**. The help query adds 2 seconds.
Elapsed wall time from first timestamp (1797175338) through final check (1797175540): **202 seconds**. Total experiment wall through report assembly (1797175338 → 1797175640): **302 seconds**, including instruction reading, diagnostics, verification and orchestration gaps.
This is a warm-cache measurement: baseline uv prepared only the local a2kay package and installed 214 packages. It is not a cold network install benchmark.

## Timed commands

Every row below was bracketed with `date +%s`; durations are integer wall seconds. Commands ran via `(cd <clone> && ...)`, from the harness's separate cwd. Python project selection leaves blueprint's repo argument at the clone root. `--json` changes output format only; neither check used `--write` or `--audit`.

| Step | Command | Start epoch | End epoch | Seconds | Result |
|---|---|---:|---:|---:|---|
| Initial sync attempt | uv sync --locked (original PATH) | 1797175356 | 1797175356 | 0 | failed: uv mise shim refused untrusted config |
| Root sync diagnostic | uv sync --locked (standalone uv) | 1797175370 | 1797175370 | 0 | failed: no root pyproject.toml |
| Baseline sync | uv sync --project backend --locked | 1797175376 | 1797175378 | 2 | exit 0 |
| Help | uv run --project backend blueprint check --help | 1797175389 | 1797175391 | 2 | exit 0 |
| Baseline check | uv run --project backend blueprint check --repo . --json | 1797175408 | 1797175418 | 10 | exit 0 |
| Pin edit | replace all 49 tag occurrences in backend/pyproject.toml | 1797175436 | 1797175436 | 0 | count asserted |
| Upgrade lock | uv lock --project backend | 1797175437 | 1797175499 | 62 | exit 0 |
| Upgrade sync | uv sync --project backend | 1797175512 | 1797175521 | 9 | exit 0 |
| Render | uv run --project backend blueprint gate render | 1797175526 | 1797175528 | 2 | exit 0, empty output |
| Upgrade check | uv run --project backend blueprint check --repo . --json | 1797175536 | 1797175540 | 4 | exit 0 |
| Final verification | installed versions, git diff --check/--stat/--numstat | 1797175569 | 1797175569 | 0 | versions correct; diff whitespace clean |

Standalone uv exists at `/Users/iorlas/.local/bin/uv`; the original first PATH entry was `/Users/iorlas/.local/share/mise/shims/uv`. For subsequent uv commands PATH was `/Users/iorlas/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin`, excluding mise shims. No software was installed to make this adjustment. System Python was used for report/count processing.

## Fresh-clone limitation and skipped work

**fresh clone: mise untrusted blocks any command that invokes mise**

The initial uv attempt printed:

```text
mise ERROR error parsing config file: <clone>/.config/mise.toml
mise ERROR Config files in <clone>/.config/mise.toml are not trusted.
Trust them with `mise trust`.
mise ERROR Version: 2026.12.4 macos-arm64 (2026-12-06)
```

The standalone root sync then printed `error: No pyproject.toml found in current directory or any parent directory`. This matches AGENTS.md's Python-project location; the experiment uses `--project backend` thereafter.

`blueprint check --help` documents `--audit` as opting into slow/machine-state checkpoints. Installed source marks `gate.clean-clone` audit-only. Plain check excludes it, so it never started, never exceeded 5 minutes, and needed no cancellation. To skip it, omit `--audit`; this CLI offers no individual `--skip` flag. Source inspection also showed its setup invokes `mise trust --yes .` and `mise install --locked`, which are prohibited in this experiment.

Skipped: `blueprint check --audit` and its audit-only rows (including gate.clean-clone, installed hooks/tool-version and Beads machine-state probes); `just tools` (mise trust/install); `just doctor` (mise ls); `just install` (mise-managed pnpm/prek setup); and full `just check` / `just check-all` and their mise-tool lanes (frontend/browser/generated-ui, secrets, scripts, images/workflows and Beads setup). No mise-managed tooling or node/browser downloads were installed. Blueprint internally inspected the existing just graph/dry-run using the available standalone just; that did not execute recipes.

This result establishes blueprint conformance for the default check, **not** product test-suite compatibility or a green full gate. In particular, the shared tag also changes any-agent 0.24.0 → 0.31.0, lean-wire 0.5.0 → 0.6.0, and verbs 0.4.0 → 0.5.0. Those runtime API changes were not validated by running the application suite.

## Hand steps and instruction accuracy

Performed: locate standalone uv; use `--project backend`; replace 49 tags (including gate-runner-python, gate-runner, content-digest and all companion sources); lock, sync, render and check. No hand remediation or init was needed for blueprint's rows. No conformance overrides were added.

If a complete fresh-clone/full-gate claim is required later, the coordinator/owner must handle trust and pinned tools, Beads bootstrap and hook setup, then run the full gate/audit. Those actions were deliberately excluded here. Repository instructions also ask for a post-run survey at docs/blueprint/survey.md; it was not authored as part of the requested minimal bump/run measurement. No issue-tracker records were changed.

AGENTS.md is internally inconsistent about config paths:

| Instruction/path | Exists? | Finding |
|---|---|---|
| AGENTS.md layout: root blueprint.toml | no | stale root location |
| AGENTS.md Repo additions: .config/blueprint.toml | yes | correct actual location |
| generated constitution/gate docs: docs/blueprint/blueprint.toml | no | stale location in referenced instructions |
| backend/pyproject.toml and backend/uv.lock | yes | Python-layout instructions match |
| AGENTS.md mentions root mise.toml | no | actual .config/mise.toml and .config/mise.lock exist |

The docs/agents files read from AGENTS.md's triggered links existed. No stale prose was repaired: the purpose was to expose the upgrade's natural cost.

## Uncommitted tracked diff

```text
 backend/pyproject.toml |  98 ++++++++++++------------
 backend/uv.lock        | 203 +++++++++++++++++++++++++------------------------
 2 files changed, 151 insertions(+), 150 deletions(-)
```

backend/pyproject.toml: 49 insertions, 49 deletions (49 tag replacements).
backend/uv.lock: 102 insertions, 101 deletions.
The shelf git revision advances from b70cfc8a70978abc395c297f5a9e2ada08ca4a26 to bb6283a7fb9c1fb8a197771cae779c13633bd894.
`git diff --check` passed. All edits remain uncommitted. Temporary raw evidence was embedded below and then removed from the clone so it does not add untracked experiment files.

## Full command outputs

The JSON below is stdout redirected by the experiment, not blueprint's `--write` reports. Empty stderr/output is explicitly noted. One ancillary final `rg` verification could not run after the reduced PATH removed rg; the same tag counts were verified with system Python (49 new pins, zero old pins). An earlier read-only file search named the absent root mise.toml and returned a missing-file diagnostic; it changed nothing.

### 01-sync.txt

```text
Using CPython 3.12.13 interpreter at: /Users/iorlas/.local/bin/python3.12
Creating virtual environment at: backend/.venv
Resolved 225 packages in 5ms
   Building a2kay @ file:///private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay/backend
      Built a2kay @ file:///private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay/backend
Prepared 1 package in 1.09s
Installed 214 packages in 690ms
 + a2effect==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/a2effect)
 + a2kay==0.1.0 (from file:///private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay/backend)
 + aiofile==3.12.3
 + annotated-types==0.8.0
 + any-agent==0.24.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-agent)
 + any-agent-session==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-agent-session)
 + any-failure-fp==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-failure-fp)
 + any-file==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-file)
 + any-frontmatter==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-frontmatter)
 + any-knowledge==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-knowledge)
 + any-lease==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-lease)
 + any-llm==0.13.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-llm)
 + any-markdown==0.8.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-markdown)
 + any-objectstore==0.1.2 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-objectstore)
 + any-proc==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-proc)
 + any-work==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-work)
 + anyascii==0.3.3
 + anyembed==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/anyembed)
 + anyio==4.15.1
 + app-dirs==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/app-dirs)
 + asgi-gate==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/asgi-gate)
 + async-scope==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/async-scope)
 + atomic-io==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/atomic-io)
 + attrs==26.1.0
 + authlib==1.9.10
 + babel==2.18.0
 + bdd-tags==0.1.1 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/bdd-tags)
 + beartype==0.23.1
 + beautifulsoup4==4.15.0
 + blueprint==0.43.4 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/blueprint)
 + boolean-py==5.0
 + boto3==1.44.18
 + botocore==1.44.18
 + cachecontrol==0.15.0
 + cachetools==7.2.1
 + caio==0.12.9
 + certifi==2026.11.20
 + cffi==2.1.1
 + charset-normalizer==3.5.2
 + child-env==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/child-env)
 + click==8.5.0
 + cobble==0.1.4
 + codespell==2.4.3
 + content-digest==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/content-digest)
 + convert-md==0.12.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/convert-md)
 + courlan==1.4.0
 + coverage==7.16.2
 + croniter==6.2.4
 + cryptography==50.0.2
 + cyclonedx-python-lib==11.14.0
 + cyclopts==5.2.0
 + dateparser==1.4.3
 + defusedxml==0.7.1
 + deptry==0.25.1
 + dir-trust==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/dir-trust)
 + diskcache==5.6.3
 + dnspython==2.9.2
 + docstring-parser==0.18.0
 + due-schedule==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/due-schedule)
 + email-validator==2.3.0
 + et-xmlfile==2.0.0
 + event-bus==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/event-bus)
 + exceptiongroup==1.3.1
 + execnet==2.1.2
 + fastmcp==3.4.11
 + fastmcp-slim==3.4.11
 + filelock==4.3.2
 + flatbuffers==25.12.19
 + fsspec==2026.9.0
 + fts-query==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/fts-query)
 + gate-runner==0.14.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/gate-runner)
 + gate-runner-python==0.4.1 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/gate-runner-python)
 + gherkin-official==29.0.0
 + git-porcelain==0.32.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/git-porcelain)
 + griffelib==2.3.2
 + grimp==3.20
 + h11==0.16.0
 + hf-xet==1.7.0
 + html2text==2025.4.15
 + htmldate==1.11.0
 + httpcore==1.0.9
 + httpx==0.28.1
 + httpx-sse==0.4.3
 + huggingface-hub==1.33.0
 + idna==3.20
 + import-linter==2.17
 + iniconfig==2.3.1
 + jaraco-classes==3.4.0
 + jaraco-context==6.1.2
 + jaraco-functools==4.6.0
 + jinja2==3.1.6
 + jmespath==1.1.0
 + joserfc==1.8.0
 + json-match==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/json-match)
 + jsonl-log==0.9.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/jsonl-log)
 + jsonref==1.1.0
 + jsonschema==4.26.0
 + jsonschema-path==0.5.0
 + jsonschema-specifications==2025.9.1
 + justext==3.0.2
 + keyring==25.7.0
 + launchd-agent==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/launchd-agent)
 + lean-wire==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/lean-wire)
 + license-expression==30.4.4
 + llama-cpp-python==0.3.36
 + llm-wobble==0.7.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/llm-wobble)
 + lxml==6.1.3
 + lxml-html-clean==0.4.7
 + magika==0.6.3
 + mako==1.4.3
 + mammoth==1.11.0
 + managed-region==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/managed-region)
 + markdown-it-py==4.2.0
 + markdownify==1.2.3
 + markitdown==0.1.8
 + markupsafe==3.0.4
 + mcp==1.30.0
 + mcp-bridge==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-bridge)
 + mcp-call==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-call)
 + mcp-clients==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-clients)
 + mcp-steps==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-steps)
 + mdurl==0.1.2
 + more-itertools==11.1.0
 + msgpack==1.2.4
 + numpy==2.5.4
 + onnxruntime==1.31.0
 + openapi-pydantic==0.6.0
 + openpyxl==3.1.5
 + opentelemetry-api==1.45.2
 + packageurl-python==0.17.6
 + packaging==26.3
 + page-tsv==0.7.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/page-tsv)
 + parse==1.22.3
 + parse-type==0.6.6
 + partial-time==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/partial-time)
 + path-pattern==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/path-pattern)
 + pathable==0.6.0
 + pillow==13.0.0
 + pip==26.3
 + pip-api==0.0.35
 + pip-audit==2.10.1
 + pip-requirements-parser==32.0.1
 + platformdirs==4.13.0
 + pluggy==1.6.0
 + plugin-surface==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/plugin-surface)
 + process-lock==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/process-lock)
 + protobuf==7.36.2
 + py-key-value-aio==0.4.6
 + py-serializable==2.2.0
 + pycparser==3.11
 + pydantic==2.14.1
 + pydantic-core==2.50.1
 + pydantic-settings==2.15.0
 + pygments==2.21.0
 + pyjwt==2.15.1
 + pymupdf==1.28.2
 + pymupdf4llm==0.3.4
 + pyparsing==3.3.3
 + pyperclip==1.11.0
 + pyrefly==1.5.2
 + pytest==9.1.1
 + pytest-bdd==9.0.1
 + pytest-cov==6.3.0
 + pytest-timeout==2.4.0
 + pytest-xdist==3.8.0
 + python-dateutil==2.9.0.post0
 + python-dotenv==1.2.4
 + python-multipart==0.0.32
 + python-pptx==1.0.2
 + pytz==2026.5
 + pyyaml==6.0.3
 + rapidfuzz==3.14.6
 + referencing==0.37.0
 + regex==2026.9.29
 + requests==2.34.2
 + requirements-parser==0.13.1
 + rich==15.0.0
 + rich-rst==2.2.0
 + rpds-py==2026.9.1
 + ruamel-yaml==0.19.1
 + ruff==0.17.6
 + s3transfer==0.19.3
 + settings-base==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/settings-base)
 + six==1.17.0
 + sortedcontainers==2.4.0
 + soupsieve==4.1.3
 + sqlite-sidecar==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/sqlite-sidecar)
 + sqlite-store==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/sqlite-store)
 + sqlite-vec==0.1.9
 + sse-starlette==3.5.0
 + starlette==1.7.0
 + stream-proc==0.20.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/stream-proc)
 + tabulate==0.10.0
 + tld==0.13.2
 + tokenizers==0.23.3
 + tomli==2.5.0
 + tomli-w==1.2.0
 + tqdm==4.70.1
 + trafilatura==2.3.1
 + types-jsonschema==4.26.0.20261006
 + types-openpyxl==3.1.5.20260827
 + typing-extensions==4.16.0
 + typing-inspection==0.4.4
 + tzlocal==5.4.4
 + uncalled-for==0.4.1
 + urllib3==2.8.0
 + uvicorn==0.54.0
 + verb-cli==0.8.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/verb-cli)
 + verbs==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/verbs)
 + watchfiles==1.3.0
 + websockets==17.2
 + xlsxwriter==3.2.9
 + yaml-merge==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/yaml-merge)
 + zstandard==0.25.0

```

### 02-help.txt

```text
usage: blueprint check [-h] [--repo REPO] [--concern CONCERN] [--audit]
                       [--list [PREFIX]] [--json | --brief] [--write]

options:
  -h, --help         show this help message and exit
  --repo REPO        the repository to judge (default: cwd)
  --concern CONCERN  only this concern's checkpoints
  --audit            also run the audit-only checkpoints: slow ones, and ones
                     needing this machine's own state (bd's database)
  --list [PREFIX]    list the checkpoints instead (id, statement, what turns
                     it on), only ids starting with PREFIX; --json for JSON
  --json             print JSON
  --brief            print only what is not passing, one line each (what `just
                     blueprint` prints)
  --write            write the reports to .config/blueprint/reports/ (git-
                     ignored), the audit record to docs/blueprint/

```

### 03-baseline.json

```json
{
  "profile": {
    "kind": "application",
    "surfaces": [
      "cli",
      "mcp-server",
      "http-server"
    ],
    "traits": [
      "stores-data",
      "llm-backed"
    ],
    "stacks": [
      "python-uv",
      "compose",
      "dockerfile",
      "node"
    ],
    "tracker": "beads"
  },
  "overrides": [
    {
      "id": "detection",
      "scope": "packaging/macos/build_app.sh",
      "reason": "macOS-only tool the owner runs by hand; nothing in the gate can execute it",
      "decided_by": "owner",
      "expires": "2027-04-12",
      "adr": "",
      "problem": null
    },
    {
      "id": "detection",
      "scope": "tools/owner_install/update.sh",
      "reason": "macOS-only tool the owner runs by hand; nothing in the gate can execute it",
      "decided_by": "owner",
      "expires": "2027-04-12",
      "adr": "",
      "problem": null
    },
    {
      "id": "stack.python-uv.python-range",
      "scope": "",
      "reason": "onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve",
      "decided_by": "owner",
      "expires": "2027-01-29",
      "adr": "",
      "problem": null
    },
    {
      "id": "gate.no-ci",
      "scope": ".github/workflows/image.yml",
      "reason": "image build and homelab deploy on every push to main (ADR 0094); no check runs in it",
      "decided_by": "owner",
      "expires": "2027-05-28",
      "adr": "",
      "problem": null
    }
  ],
  "notices": [],
  "facts_and_evidence": {
    "facts": [
      {
        "claim": "cli",
        "where": "backend/pyproject.toml:137",
        "status": "awaiting judgement"
      }
    ],
    "evidence": [
      {
        "claim": "mcp-server",
        "where": "backend/pyproject.toml:76",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "http-server",
        "where": "backend/pyproject.toml:80",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "stores-data",
        "where": "backend/pyproject.toml:56",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "llm-backed",
        "where": "backend/pyproject.toml:37",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "stores-data",
        "where": "deploy/compose.yml:41",
        "confidence": "low",
        "status": "accepted"
      }
    ]
  },
  "set_hash": "6524c4bf0094",
  "problems": [],
  "rows": [
    {
      "id": "secrets.encrypted",
      "concern": "secrets",
      "statement": "every sops file in git is encrypted: sops markers on every value, no plaintext line",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no sops files and no .sops.yaml: this repo seals no secrets",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "secrets.rule-coverage",
      "concern": "secrets",
      "statement": "every sops file matches a creation_rules path_regex in .sops.yaml",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no sops files and no .sops.yaml: this repo seals no secrets",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "stack.python-uv.cli-help-tested",
      "concern": "stack/python-uv",
      "statement": "every console script and directly run script has a test that runs it with --help (ADR 0025)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 console script(s) and 11 directly run script(s), each run with --help by a test",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.profile",
      "concern": "stack/python-uv",
      "statement": "the shelf has a profile for python-uv: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "evidenced profile: toolchain: uv, with a committed lockfile and a declared Python range · formatter: ruff format · linter: ruff check, the shelf's rule set · types: pyrefly, strict preset · spelling: codespell · dependencies: deptry (unused, missing, transitive) · tests: pytest, strict markers · coverage: pytest-cov with a floor · architecture: import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each · hooks: prek runs `blueprint gate hook` on the staged files: secret scan, guard, preset drift, ruff check and format --check · stdlib-shadow: blueprint's `stdlib-shadow` step: no tracked `*.py` file or package folder is named like a standard library module where a script run puts it first on sys.path (`scripts/queue.py` broke 729 jobs: `module 'queue' has no attribute 'SimpleQueue'`); the repo's reasoned exceptions, each with an optional `until`, are `.config/stdlib-shadow/allow.toml` · dep-audit: blueprint's `dep-audit` step: pip-audit (a dev dependency, pinned by uv.lock) over the exported lock; a known vulnerability fails unless `.config/dep-audit/exceptions.toml` allows it with a reason and an `until` date, and an entry no longer needed fails too; python-uv detected from backend/pyproject.toml, backend/uv.lock; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.toolchain",
      "concern": "stack/python-uv",
      "statement": "python-uv toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "uv, with a committed lockfile and a declared Python range, run by the gate (`uv lock --check`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.formatter",
      "concern": "stack/python-uv",
      "statement": "python-uv formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint`, which runs `ruff format --check` over the repo's [tool.blueprint.gate] paths, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.linter",
      "concern": "stack/python-uv",
      "statement": "python-uv linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint`, which runs `ruff check` over the repo's [tool.blueprint.gate] paths, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.types",
      "concern": "stack/python-uv",
      "statement": "python-uv types: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pyrefly, strict preset, run by the gate (`pyrefly check`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.dependencies",
      "concern": "stack/python-uv",
      "statement": "python-uv dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "deptry (unused, missing, transitive), run by the gate (`deptry`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.tests",
      "concern": "stack/python-uv",
      "statement": "python-uv tests: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pytest, strict markers; the gate reaches a test runner",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.coverage",
      "concern": "stack/python-uv",
      "statement": "python-uv coverage: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate test-all`: `[tool.blueprint.test] floor`, then `[tool.coverage.report] fail_under`, then 65, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.spelling",
      "concern": "stack/python-uv",
      "statement": "python-uv spelling: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint`, which runs ruff and codespell over the repo's [tool.blueprint.gate] paths, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.architecture",
      "concern": "stack/python-uv",
      "statement": "python-uv architecture: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each, run by the gate (`lint-imports`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.hooks",
      "concern": "stack/python-uv",
      "statement": "python-uv hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek runs `blueprint gate hook` on the staged files: secret scan, guard, preset drift, ruff check and format --check",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.stdlib-shadow",
      "concern": "stack/python-uv",
      "statement": "python-uv stdlib-shadow: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's `stdlib-shadow` step: no tracked `*.py` file or package folder is named like a standard library module where a script run puts it first on sys.path (`scripts/queue.py` broke 729 jobs: `module 'queue' has no attribute 'SimpleQueue'`); the repo's reasoned exceptions, each with an optional `until`, are `.config/stdlib-shadow/allow.toml`, run by the gate (`blueprint.stdlib_shadow`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.dep-audit",
      "concern": "stack/python-uv",
      "statement": "python-uv dep-audit: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's `dep-audit` step: pip-audit (a dev dependency, pinned by uv.lock) over the exported lock; a known vulnerability fails unless `.config/dep-audit/exceptions.toml` allows it with a reason and an `until` date, and an entry no longer needed fails too, run by the gate (`blueprint.dep_audit`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.compose.profile",
      "concern": "stack/compose",
      "statement": "the shelf has a profile for compose: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile: formatter: yamlfmt 0.21.0 (google/yamlfmt; mise `yamlfmt`, pinned) `-lint` over hand-written compose files, with a committed .yamlfmt.yaml (`formatter: {type: basic, retain_line_breaks_single: true}`). Seen red on a planted badly indented file (exit 1) and green after `yamlfmt` rewrote it (exit 0); comments are kept (comment count unchanged on all 19 homelab stacks/*/compose.yml) but trailing comments are re-spaced to one space, so hand-aligned comment columns are lost. Prettier 3.6.2 behaves the same and also expands flow lists `[..]` into block form (201 diff lines against yamlfmt's 116). Generated compose (homelab hosts/*/rendered, 20 of 20 files not clean) is not formatted: the renderer is its formatter, and it is changed at its source · linter: dclint 3.1.0 (zavoloklom/docker-compose-linter, npm `dclint`, pinned) with `--max-warnings 0` and a committed .dclintrc listing every disabled rule with a reason; on top of Docker's own schema check (the types row). Seen red on a planted file: no-unbound-port-interfaces and service-image-require-explicit-tag are errors (exit 1); on real files the default exit code is 0 even with warnings, so --max-warnings 0 is what makes the gate fail. It does NOT flag `privileged: true` (no such rule), so the policy row below carries that. Watch item: last release 2025-07-24 and last non-CI commit 2025-09; not abandoned yet (issues still opened 2026-04), but if it goes a full year without a release the role passes to a conftest policy. Dockerfiles beside the compose files are the dockerfile stack's (its linter row: hadolint) · types: `docker compose -f <file> config --no-interpolate -q` per compose file: Docker's own schema validation (unknown keys, wrong types), no environment needed. Seen red on a planted unknown key (`additional properties 'bogus_key' not allowed`) and on a wrong type (`restart must be a string`), green on three real stacks. Without --no-interpolate the command fails on any `${VAR:?}` (homelab: A2WEB_ZYTE_KEY missing) and warns on every unset ${VAR}; homelab's own tools/doctor.py instead fills each referenced variable with a placeholder so types are checked after interpolation, which is stricter and also acceptable · dependencies: every `image:` is `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine): `docker compose -f <file> config --no-interpolate --format json | jq -e '[.services[].image // empty | select(test(\"@sha256:[0-9a-f]{64}$\") | not)] | length == 0'`. Seen red on a planted `nginx:latest`, green on two real stacks; homelab has 0 unpinned images across its 19 files and already enforces the same rule in tools/doctor.py (DIGEST_RE), which CI runs but `just check` does not. Staying current is a separate, reported job (homelab: tools/check-updates.py, read-only report of images behind upstream) so a pin never means a frozen stack · tests: two static checks over what is deployed, because a stack smoke (`docker compose up --wait`) needs a daemon and the stacks' secrets. (1) healthcheck policy: every service has a healthcheck (conftest rule in the compose-policy recipe), because the deploy waits on health; seen red on a planted file and on 8 real homelab services (cadvisor, vector x2 hosts, openobserve, keys, qbittorrent-mcp, oauth2-proxy), exit 1. (2) a pytest over the deploy bundle: build the bundle and assert each tracked executable file ships executable (the 2026-10-01 abiotic-factor incident: a 0644 start script crash-looped). Seen red (exit 1) on a planted mode-644 start script and green at 755; homelab's existing 44 deploy tests stayed GREEN on the same plant, so they do not cover it · spelling: typos (crate-ci) or codespell with a committed config; it reads comments and service names in compose files · architecture: conftest 0.71.1 (OPA 1.21.1; mise `conftest`, pinned) with policy/compose.rego (recipe `compose-policy`), run on the compose YAML directly: `conftest test --combine --policy policy .config/blueprint.toml $(git ls-files 'hosts/*/rendered/*/compose.y*ml')` (--combine hands the policy the compose files and blueprint.toml together; conftest 0.71.1 loads only .json/.yaml through `--data`, so the TOML is an input, not `data.override`); no Docker CLI or `compose config` needed. Five deny rules: privileged, network_mode: host, docker socket mount (short and long volume syntax), a published port with no host IP (short and long syntax), a service on no declared network (no `networks:` key, or a name absent from top-level `networks:`). An exception is an `[[override]]` in .config/blueprint.toml (the one override format): `id = \"compose.<rule>\"` (privileged, host_network, docker_socket, unbound_port, default_network, healthcheck), `scope = \"service:<name>\"`, a reason, `decided_by`, and `expires` or `adr`; a blank reason or an expired date does not count. It sits outside the compose files, so recording an exemption recreates no container (homelab 2026-10: a per-service key would have redeployed 19 placements). The old `x-policy-exempt` key still excuses, with a conftest warning that names the override to write; a run without `--combine` warns too and reads no overrides. Seen green on a clean planted file (exit 0), red on 6 of 6 planted violations (exit 1; the exempted 7th service passed), and the rego unit tests pass (`conftest verify`). On homelab's 20 rendered files it reports 34 findings (privileged and host network: cadvisor/node-exporter/vector/victoria x2 hosts; docker.sock: traefik, vector, game-ops logs; unbound ports: traefik 80, game UDP ports; no network: 16 services), all of which homelab accepts today through stack.toml allow entries, so adopting means copying those into `[[override]]` entries. The caveat: it reads the file as written, so `${VAR}`-built ports and multi-file merges (compose.override) are not resolved; run it on the merged `config --format json` where those exist · hooks: prek per commit on staged compose files: docker compose config --no-interpolate, dclint, and the digest-pin filter; provisional: written, not yet proven in a second repo; compose detected from deploy/compose.yml; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.toolchain",
      "concern": "stack/compose",
      "statement": "compose toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "Compose has no language or SDK version: the top-level `version:` key is obsolete, and the engine and compose plugin are properties of the host (homelab: the NixOS docker module in the pinned nixpkgs). Image digests are the lockfile; see the dependencies row",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.formatter",
      "concern": "stack/compose",
      "statement": "compose formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "yamlfmt 0.21.0 (google/yamlfmt; mise `yamlfmt`, pinned) `-lint` over hand-written compose files, with a committed .yamlfmt.yaml (`formatter: {type: basic, retain_line_breaks_single: true}`). Seen red on a planted badly indented file (exit 1) and green after `yamlfmt` rewrote it (exit 0); comments are kept (comment count unchanged on all 19 homelab stacks/*/compose.yml) but trailing comments are re-spaced to one space, so hand-aligned comment columns are lost. Prettier 3.6.2 behaves the same and also expands flow lists `[..]` into block form (201 diff lines against yamlfmt's 116). Generated compose (homelab hosts/*/rendered, 20 of 20 files not clean) is not formatted: the renderer is its formatter, and it is changed at its source, run by the gate (`yamlfmt`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.linter",
      "concern": "stack/compose",
      "statement": "compose linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "dclint 3.1.0 (zavoloklom/docker-compose-linter, npm `dclint`, pinned) with `--max-warnings 0` and a committed .dclintrc listing every disabled rule with a reason; on top of Docker's own schema check (the types row). Seen red on a planted file: no-unbound-port-interfaces and service-image-require-explicit-tag are errors (exit 1); on real files the default exit code is 0 even with warnings, so --max-warnings 0 is what makes the gate fail. It does NOT flag `privileged: true` (no such rule), so the policy row below carries that. Watch item: last release 2025-07-24 and last non-CI commit 2025-09; not abandoned yet (issues still opened 2026-04), but if it goes a full year without a release the role passes to a conftest policy. Dockerfiles beside the compose files are the dockerfile stack's (its linter row: hadolint), run by the gate (`dclint`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.types",
      "concern": "stack/compose",
      "statement": "compose types: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`docker compose -f <file> config --no-interpolate -q` per compose file: Docker's own schema validation (unknown keys, wrong types), no environment needed. Seen red on a planted unknown key (`additional properties 'bogus_key' not allowed`) and on a wrong type (`restart must be a string`), green on three real stacks. Without --no-interpolate the command fails on any `${VAR:?}` (homelab: A2WEB_ZYTE_KEY missing) and warns on every unset ${VAR}; homelab's own tools/doctor.py instead fills each referenced variable with a placeholder so types are checked after interpolation, which is stricter and also acceptable, run by the gate (`config --no-interpolate`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.dependencies",
      "concern": "stack/compose",
      "statement": "compose dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered `images` step (`[tool.blueprint.gate] image-pins = true`) runs `blueprint.compose_pins` over every tracked compose file, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.tests",
      "concern": "stack/compose",
      "statement": "compose tests: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "not applicable here: it applies to the repo is deployed: a classified deployed trait, and none is found",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.spelling",
      "concern": "stack/compose",
      "statement": "compose spelling: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint` or `gate spell`, which run codespell (its `[tool.codespell]` config is the repo's), run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.architecture",
      "concern": "stack/compose",
      "statement": "compose architecture: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "not applicable here: it applies to the repo is deployed: a classified deployed trait, and none is found",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.hooks",
      "concern": "stack/compose",
      "statement": "compose hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek per commit on staged compose files: docker compose config --no-interpolate, dclint, and the digest-pin filter",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.profile",
      "concern": "stack/dockerfile",
      "statement": "the shelf has a profile for dockerfile: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile: formatter: dockerfmt 0.5.4 (reteps/dockerfmt, mise `aqua:reteps/dockerfmt`, pinned) as `dockerfmt --check -n <file>` per tracked Dockerfile (the default indent, 4); `-w -n` rewrites. It formats directives and the shell inside RUN (shfmt). Seen red (exit 1, no diff printed: it prints `<file> is not formatted`) on a planted file (lower-case keywords, blank runs) and on 5 of 5 real Dockerfiles from three repos (5 to 55 changed lines each: indent of continued lines, `&&` aligned, `> file` to `>file`, a RUN --mount line split); green (exit 0) on all of them after `-w`, and a second `-w` changes nothing (idempotent). Maintained: v0.5.4 released 2026-06-27, 4 open issues. dockerfile-utils (last release 2025-07) and prettier-plugin-dockerfile (no such npm package found) are out. Adopting is a one-time reformat of every Dockerfile; a repo that will not reformat keeps `untested` rather than a gate that is red from day one · linter: hadolint 2.15.1 (hadolint/hadolint; mise `hadolint`, pinned) over every tracked Dockerfile, with a committed .hadolint.yaml. Exit 1 on any warning (the default threshold); seen red on four real files (DL3008 apt pin, DL4006 pipefail, DL3013 pip pin, DL3022 COPY --from a named build context) and on a planted `FROM ubuntu:latest` with a bare `apt-get install` (DL3007, DL3008, DL3014, DL3015). Never `--failure-threshold error`: it passed a file with real warnings · dependencies: every FROM, `COPY --from=<image>` and `RUN --mount=from=<image>` is `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine; hadolint DL3006/DL3007 force a tag, never a digest), judged by the `dockerfile-pins` recipe (stdlib, no network). Exempt: `scratch`, an earlier stage alias, a stage number, and a bare name in COPY --from (a `--build-context`, e.g. `--from=shelf`). An ARG default before the first FROM is substituted; an ARG with no default is a finding. Seen red (exit 1) on a planted file (`:latest`, a bare `nginx`, an ARG-built `python:${PY}-slim`, a `COPY --from=uv:0.13.0`) and on 9 real unpinned references in 4 Dockerfiles; green (exit 0) on homelab's images/devbox (digest-pinned) and on a planted file of pinned forms. The digest to write comes from `crane digest <image:tag>` (network; seen: exit 0, one sha256 line). Keeping a pin from freezing a shipped image is the ship-updater row's · tests: every image is built by the gate (a Dockerfile nothing builds is untested, and a build that breaks is found at the deploy). A test image the gate builds (a2kay's scripts/prune/test.Dockerfile, the shelf's tools/gate/gate.Dockerfile) is exercised by that gate: a recipe `just check` reaches names its path (`docker build -f <path>`). Each Dockerfile is judged on its own: a `docker build` line in the gate names its path (`docker build -f <path>`). `docker build --check -f <path>` counts: BuildKit parses and lints the file in about a second and runs no layer, so a failing `RUN` is found only by a full build; a path in a comment or an `echo` counts for nothing. · hooks: prek hook per commit on staged Dockerfiles: hadolint · ship-updater: a pinned base image does not freeze a shipped image: an updater proposes the digest bumps, Dependabot's docker ecosystem (built into GitHub; whether it reads a `*.Dockerfile` name is not verified, so its first PR is the check), Renovate `pinDigests`, or the repo's own report of images behind upstream (homelab: tools/check-updates.py); provisional: written, not yet proven in a second repo; dockerfile detected from deploy/Dockerfile; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.toolchain",
      "concern": "stack/dockerfile",
      "statement": "dockerfile toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "a Dockerfile has no language version of its own; base images and tool images (`COPY --from=ghcr.io/astral-sh/uv:<ver>`) are pinned in the dependencies row, and a python-uv repo's uv-ci row checks the uv one",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.formatter",
      "concern": "stack/dockerfile",
      "statement": "dockerfile formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "dockerfmt 0.5.4 (reteps/dockerfmt, mise `aqua:reteps/dockerfmt`, pinned) as `dockerfmt --check -n <file>` per tracked Dockerfile (the default indent, 4); `-w -n` rewrites. It formats directives and the shell inside RUN (shfmt). Seen red (exit 1, no diff printed: it prints `<file> is not formatted`) on a planted file (lower-case keywords, blank runs) and on 5 of 5 real Dockerfiles from three repos (5 to 55 changed lines each: indent of continued lines, `&&` aligned, `> file` to `>file`, a RUN --mount line split); green (exit 0) on all of them after `-w`, and a second `-w` changes nothing (idempotent). Maintained: v0.5.4 released 2026-06-27, 4 open issues. dockerfile-utils (last release 2025-07) and prettier-plugin-dockerfile (no such npm package found) are out. Adopting is a one-time reformat of every Dockerfile; a repo that will not reformat keeps `untested` rather than a gate that is red from day one, run by the gate (`dockerfmt`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.linter",
      "concern": "stack/dockerfile",
      "statement": "dockerfile linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "hadolint 2.15.1 (hadolint/hadolint; mise `hadolint`, pinned) over every tracked Dockerfile, with a committed .hadolint.yaml. Exit 1 on any warning (the default threshold); seen red on four real files (DL3008 apt pin, DL4006 pipefail, DL3013 pip pin, DL3022 COPY --from a named build context) and on a planted `FROM ubuntu:latest` with a bare `apt-get install` (DL3007, DL3008, DL3014, DL3015). Never `--failure-threshold error`: it passed a file with real warnings, run by the gate (`hadolint`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.types",
      "concern": "stack/dockerfile",
      "statement": "dockerfile types: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "hadolint's parser is the static check (a syntax error is exit 1); the build itself needs a daemon",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.dependencies",
      "concern": "stack/dockerfile",
      "statement": "dockerfile dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every FROM, `COPY --from=<image>` and `RUN --mount=from=<image>` is `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine; hadolint DL3006/DL3007 force a tag, never a digest), judged by the `dockerfile-pins` recipe (stdlib, no network). Exempt: `scratch`, an earlier stage alias, a stage number, and a bare name in COPY --from (a `--build-context`, e.g. `--from=shelf`). An ARG default before the first FROM is substituted; an ARG with no default is a finding. Seen red (exit 1) on a planted file (`:latest`, a bare `nginx`, an ARG-built `python:${PY}-slim`, a `COPY --from=uv:0.13.0`) and on 9 real unpinned references in 4 Dockerfiles; green (exit 0) on homelab's images/devbox (digest-pinned) and on a planted file of pinned forms. The digest to write comes from `crane digest <image:tag>` (network; seen: exit 0, one sha256 line). Keeping a pin from freezing a shipped image is the ship-updater row's, run by the gate (`check_dockerfile_pins`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.tests",
      "concern": "stack/dockerfile",
      "statement": "dockerfile tests: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every image is built by the gate (a Dockerfile nothing builds is untested, and a build that breaks is found at the deploy). A test image the gate builds (a2kay's scripts/prune/test.Dockerfile, the shelf's tools/gate/gate.Dockerfile) is exercised by that gate: a recipe `just check` reaches names its path (`docker build -f <path>`). Each Dockerfile is judged on its own: a `docker build` line in the gate names its path (`docker build -f <path>`). `docker build --check -f <path>` counts: BuildKit parses and lints the file in about a second and runs no layer, so a failing `RUN` is found only by a full build; a path in a comment or an `echo` counts for nothing.",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.spelling",
      "concern": "stack/dockerfile",
      "statement": "dockerfile spelling: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "the repo-wide spell check (the main stack's spelling row) reads Dockerfile comments; there is nothing Dockerfile-specific to spell",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.architecture",
      "concern": "stack/dockerfile",
      "statement": "dockerfile architecture: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "an image has no layers of code to keep apart; multi-stage builds are hadolint's and the build's concern",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.hooks",
      "concern": "stack/dockerfile",
      "statement": "dockerfile hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek hook per commit on staged Dockerfiles: hadolint",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.ship-updater",
      "concern": "stack/dockerfile",
      "statement": "dockerfile ship-updater: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "not applicable here: it applies to the repo ships an image: a classified ships-image trait and a Dockerfile, and none is found",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.node.profile",
      "concern": "stack/node",
      "statement": "the shelf has a profile for node: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile: toolchain: a declared Node range (`engines.node`) and package manager (`packageManager`), one lockfile committed, installed with the lockfile frozen · formatter: Biome (format and lint in one binary, one config) · linter: Biome recommended rules raised to errors; type-aware rules through tsc, not a second linter · types: TypeScript `strict` with noUncheckedIndexedAccess, `tsc --noEmit` in the gate · dependencies: knip (unused and missing dependencies, unused exports); versions pinned by the lockfile · tests: vitest, headless, run once (not in watch mode) · coverage: vitest coverage with thresholds that fail the run (any runner whose gate enforces a floor) · spelling: typos (crate-ci) or codespell with a committed config · architecture: dependency-cruiser: forbidden-edge rules between folders and workspace packages, no circular dependencies, one .dependency-cruiser.cjs · hooks: prek runs biome and typos on staged files (pre-commit); just check on pre-push · dep-audit: blueprint's `dep-audit` step: `pnpm audit --json` over the lockfile (no install); an advisory at or above the floor (`level` in `.config/dep-audit/node.toml`, default moderate) fails unless that file allows it with a reason and an `until` date, and an entry no longer needed fails too; offline it says so and passes without recording the tree as green; provisional: written, not yet proven in a second repo; node detected from frontend/package.json; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.toolchain",
      "concern": "stack/node",
      "statement": "node toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "a declared Node range (`engines.node`) and package manager (`packageManager`), one lockfile committed, installed with the lockfile frozen, run by the gate (`--frozen-lockfile`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.formatter",
      "concern": "stack/node",
      "statement": "node formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "Biome (format and lint in one binary, one config), run by the gate (`biome ci`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.linter",
      "concern": "stack/node",
      "statement": "node linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "Biome recommended rules raised to errors; type-aware rules through tsc, not a second linter, run by the gate (`biome ci`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.types",
      "concern": "stack/node",
      "statement": "node types: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "TypeScript `strict` with noUncheckedIndexedAccess, `tsc --noEmit` in the gate, run by the gate (`tsc`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.dependencies",
      "concern": "stack/node",
      "statement": "node dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "knip (unused and missing dependencies, unused exports); versions pinned by the lockfile, run by the gate (`knip`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.tests",
      "concern": "stack/node",
      "statement": "node tests: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "vitest, headless, run once (not in watch mode); the gate reaches a test runner",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.coverage",
      "concern": "stack/node",
      "statement": "node coverage: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "coverage thresholds in the vitest config, enforced by `vitest run --coverage`, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.spelling",
      "concern": "stack/node",
      "statement": "node spelling: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint` or `gate spell`, which run codespell (its `[tool.codespell]` config is the repo's), run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.architecture",
      "concern": "stack/node",
      "statement": "node architecture: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "dependency-cruiser: forbidden-edge rules between folders and workspace packages, no circular dependencies, one .dependency-cruiser.cjs, run by the gate (`depcruise`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.hooks",
      "concern": "stack/node",
      "statement": "node hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek runs biome and typos on staged files (pre-commit); just check on pre-push",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.dep-audit",
      "concern": "stack/node",
      "statement": "node dep-audit: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's `dep-audit` step: `pnpm audit --json` over the lockfile (no install); an advisory at or above the floor (`level` in `.config/dep-audit/node.toml`, default moderate) fails unless that file allows it with a reason and an `until` date, and an entry no longer needed fails too; offline it says so and passes without recording the tree as green, run by the gate (`blueprint.node_audit`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.edges",
      "concern": "stack",
      "statement": "stacks sharing the repo touch only through a declared [[edge]] with a contract file",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "node -> python-uv via contract/schema.json",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "framework.mcp.profile",
      "concern": "framework/mcp",
      "statement": "the shelf has a profile for mcp: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile, in backend: framework-version: fastmcp (standalone, PrefectHQ) in [project].dependencies with a lower bound and a major cap, resolved in uv.lock; the negotiated protocol version is asserted in one test so an SDK bump that moves it shows as a diff · project-hygiene: stdout belongs to the protocol: no print() in server code (ruff T20 on, per-file ignore only for tests and the CLI module), logging goes to stderr; a stdio subprocess test proves the stream holds only JSON-RPC · build: a stdio smoke test starts the real entrypoint (`python -m <pkg>` or the console script) as a subprocess with fastmcp's StdioTransport, completes the handshake, lists tools, makes one call and one bad call; it runs inside `just check` as an ordinary pytest test · tests: in-memory contract tests: `Client(server)` against the built FastMCP object, no subprocess, no network; Gherkin through the shelf's mcp-steps where the steps are shared; a bad-argument call returns an is_error result an agent can act on · surface-integrity: every tool is declared with the shelf's `verbs` (`@verbs.read(open_world=...)` or `@verbs.write(destructive=..., idempotent=..., open_world=...)` on an `App`; the four hints are required, and the build check refuses a tool missing one), and one test runs `verbs.lint` so a raw `.tool(`, `add_tool(` or `FunctionTool.from_function(` fails `just check`; the tool list is a committed snapshot: wire JSON of list_tools (names, descriptions, inputSchema, outputSchema, annotations), sorted, diffed by a test; plus property tests over the live list: every tool has a description, annotations that are set (not the pessimistic defaults; with `verbs` the build check refuses a tool missing any of the four), and inputSchema.additionalProperties false · architecture: the domain core does not import fastmcp; the server module is a thin adapter (register tools, map errors, set annotations) that calls core functions; auth and transport options are read from one config object, not from tool bodies; provisional: written, not yet proven in a second repo",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.framework-version",
      "concern": "framework/mcp",
      "statement": "mcp framework-version: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "fastmcp (standalone, PrefectHQ) in [project].dependencies with a lower bound and a major cap, resolved in uv.lock; the negotiated protocol version is asserted in one test so an SDK bump that moves it shows as a diff",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.project-hygiene",
      "concern": "framework/mcp",
      "statement": "mcp project-hygiene: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "stdout belongs to the protocol: no print() in server code (ruff T20 on, per-file ignore only for tests and the CLI module), logging goes to stderr; a stdio subprocess test proves the stream holds only JSON-RPC",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.binary-assets",
      "concern": "framework/mcp",
      "statement": "mcp binary-assets: the profile's tool is set up and run",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "an MCP server ships no binary assets; resources it serves are produced by code and covered by the contract tests",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.build",
      "concern": "framework/mcp",
      "statement": "mcp build: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered test step, `blueprint gate test`, which runs pytest, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.tests",
      "concern": "framework/mcp",
      "statement": "mcp tests: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered test step, `blueprint gate test`, which runs pytest, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.surface-integrity",
      "concern": "framework/mcp",
      "statement": "mcp surface-integrity: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered test step, `blueprint gate test`, which runs pytest, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.architecture",
      "concern": "framework/mcp",
      "statement": "mcp architecture: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the domain core does not import fastmcp; the server module is a thin adapter (register tools, map errors, set annotations) that calls core functions; auth and transport options are read from one config object, not from tool bodies, run by the gate (`lint-imports`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.hooks",
      "concern": "framework/mcp",
      "statement": "mcp hooks: the profile's tool is set up and run",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no MCP-specific hook: the snapshot and contract tests are in the gate, and a hook that built the server per commit would repeat the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "hooks.no-tests-at-commit",
      "concern": "hooks",
      "statement": "no hook that runs at commit time runs the test suite or the gate: tests belong to the pre-push gate",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no commit-time hook runs tests or the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.pre-push-is-the-gate",
      "concern": "hooks",
      "statement": "pre-push hooks are only the gate, bd's own and git lfs push: no second, partial gate",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pre-push runs the gate and bd's events only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.fail-closed",
      "concern": "hooks",
      "statement": "no hook swallows its own failure (`|| true`, a trailing `exit 0`)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no hook ends in an unconditional exit 0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.no-clone-path",
      "concern": "hooks",
      "statement": "no hook is resolved through a shelf clone (SHELF_HOME, ../shelf, ~/Workspaces/shelf): the tool is a pinned dependency",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no hook path goes through a shelf clone",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.gate-always-runs",
      "concern": "hooks",
      "statement": "the pre-push gate hook sets always_run and has no files filter, so a push cannot skip it by touching other files",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the gate hook always runs",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.parses",
      "concern": "hooks",
      "statement": "no hook `entry:` is an unquoted YAML value that YAML cannot read (a `: ` or ` #` inside it)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every entry, name and args value is readable YAML",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.one-command",
      "concern": "gate",
      "statement": "`just check` exists and every recipe it names resolves",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`just --dry-run check` resolves",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.runner",
      "concern": "gate",
      "statement": "the gate runner is just: a justfile holds the gate, not a Makefile",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "a justfile holds the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.no-ci",
      "concern": "gate",
      "statement": "the repo holds no GitHub Actions configuration (no repository has CI, ADR 0027)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 GitHub Actions file(s), each excused by an [[override]] id = \"gate.no-ci\" with a reason",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.no-audit-leftovers",
      "concern": "gate",
      "statement": "docs/blueprint holds no tracked audit baseline (checkpoints.txt) or narrative report: the audit writes nothing tracked (ADR 0018)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "docs/blueprint holds no tracked baseline or audit report",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.step-inputs",
      "concern": "gate",
      "statement": "every `check` step has inputs: the blueprint default or the repo exception in gate-inputs.toml, so an unaffected commit does no work",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "23 steps have inputs (the blueprint's defaults plus this repo's exceptions)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.narrowed-inputs-have-a-reason",
      "concern": "gate",
      "statement": "a step whose default inputs gate-inputs.toml narrows says why in [narrow]",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no step narrows its default inputs",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.wide-inputs-have-a-reason",
      "concern": "gate",
      "statement": "every gate step declared `*` (runs on any change) says why in gate-inputs.toml's [wide]",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no step runs on any change",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.hooks-recipe",
      "concern": "gate",
      "statement": "prek owns the git hooks through .pre-commit-config.yaml and pre-push runs the gate",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".config/pre-commit-config.yaml owns the hooks and pre-push runs the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.runs-blueprint",
      "concern": "gate",
      "statement": "`just check` runs blueprint's per-commit checkpoints (`just blueprint`)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`just check` reaches the blueprint checkpoints (`blueprint check --brief`, or `blueprint gate blueprint`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.guards-have-red-tests",
      "concern": "gate",
      "statement": "every repo-local script `just check` runs has a test that names it",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "`just check` runs no repo-local script",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.checkers-wired",
      "concern": "gate",
      "statement": "every check/lint script under tools/ or scripts/ is run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no check_*/lint_* script under tools/ or scripts/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.superseded-scripts",
      "concern": "gate",
      "statement": "no gate script the shelf now ships as a package is copied into tools/ or scripts/",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "none of affected.py, changed.py, gate_state.py, preset_drift.py under tools/ or scripts/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.lfs-binaries",
      "concern": "gate",
      "statement": "in a repo that uses LFS, every binary blob in git is an LFS pointer",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "the repo declares no LFS pattern (.gitattributes has no filter=lfs)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.recipe-calls",
      "concern": "gate",
      "statement": "every recipe's call of blueprint uses flags that exist and runs the pinned engine, never a shelf clone",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every recipe's blueprint call uses flags that exist, from the pinned engine",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.recipe-shadowing",
      "concern": "gate",
      "statement": "the justfile redefines no recipe blueprint renders unless an [[override]] declares why (a shadowed step is unchecked)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the justfile redefines none of blueprint's 48 recipes",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.lint-paths-cover-python",
      "concern": "gate",
      "statement": "`lint-paths` in [tool.blueprint.gate], when set, covers every tracked .py file",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "861 tracked .py files, all under lint-paths (., ../.a2kay/jobs, ../tools)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-minimum-version",
      "concern": "gate",
      "statement": "the just text declares `set minimum-version`, so an older just says which version it needs",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the justfile declares minimum-version 1.58.0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-quoting",
      "concern": "gate",
      "statement": "no recipe parameter stands outside quotes in a shell body (it splits on spaces)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every parameter of the 57 recipes is quoted in its body",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-comment-paths",
      "concern": "gate",
      "statement": "a backticked path in a justfile comment exists (from the repo root or the comment's module folder)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every path named in a justfile comment exists (8 checked)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-fmt",
      "concern": "gate",
      "statement": "every justfile (the root one, the rendered parts, each module) is what `just --fmt` writes",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`just --fmt --check` passes on 11 justfile(s)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-script",
      "concern": "gate",
      "statement": "a bash recipe is `[script]` under one strict `set script-interpreter`, not a shebang header written by hand",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no shell shebang recipe, and every `[script('bash')]` has the interpreter setting",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-arg",
      "concern": "gate",
      "statement": "a recipe parameter its body compares against fixed words carries an `[arg(pattern=...)]` (a bad value fails at parse)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every parameter a body compares against fixed words has an `[arg]` pattern",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-shellcheck",
      "concern": "gate",
      "statement": "every shebang-bash or `[script]` recipe body passes shellcheck (interpolations replaced by a word)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "12 recipe bodies pass shellcheck",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.module-declared",
      "concern": "gate",
      "statement": "every code folder below the root is a declared [[module]] named by its folder, with its folder and its own mod.just",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "2 declared module(s), each with its folder and mod.just: frontend, backend",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.module-snippets",
      "concern": "gate",
      "statement": "the plugin snippets composed into a module do not collide with each other or with its mod.just, and fit its stacks",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no declared module or no plugin snippet",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.tracker",
      "concern": "backlog",
      "statement": "the repo tracks its work in beads",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "beads initialised (.beads/config.yaml)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.lock-ignored",
      "concern": "backlog",
      "statement": "bd's lock file beside .beads/ (.beads.gate.lock) is git-ignored",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".beads.gate.lock is git-ignored",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-tracked-export",
      "concern": "backlog",
      "statement": "no beads JSONL export is tracked by git (the Dolt history is the record)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no JSONL under .beads is tracked",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-export-file",
      "concern": "backlog",
      "statement": "no .beads/issues.jsonl on disk: it is a passive export, not a sync path",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no .beads/issues.jsonl",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-duplicate-remote",
      "concern": "backlog",
      "statement": "`sync.remote` does not repeat git origin (bd derives the Dolt remote from origin; a copy drifts, e.g. ssh against https)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no sync.remote: bd uses git origin",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.hooks-recipe",
      "concern": "backlog",
      "statement": "bd's five events run from the prek config (`bd hooks run <event>`), the config installs every stage, and no bd hook files are tracked",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".config/pre-commit-config.yaml runs bd's five events",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.worktree-database",
      "concern": "backlog",
      "statement": "a linked git worktree holds no bd database of its own: every worktree shares the main checkout's",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "not a linked worktree",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-local-override",
      "concern": "backlog",
      "statement": "nothing outside .beads/config.yaml weakens bd: no config.local.yaml, no BD_* in the session env",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no local file or session env overrides bd",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-tracker-file",
      "concern": "backlog",
      "statement": "no second backlog: no TODO.md or docs/backlog.md beside beads",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "beads is the only backlog",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.hooks-spare-beads",
      "concern": "backlog",
      "statement": "an end-of-file-fixer hook excludes .beads/, which bd writes",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no end-of-file-fixer reaches .beads/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.beads-sync",
      "concern": "hooks",
      "statement": "a beads repo syncs through `bd sync`: at pre-push (fatal) and on post-merge and post-checkout (pull)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`bd sync` runs at pre-push, post-merge and post-checkout",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "agents.bd-metrics-off",
      "concern": "agents",
      "statement": "every agent session runs bd with metrics off (BD_DISABLE_METRICS=1 in .claude/settings.json)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "BD_DISABLE_METRICS=1 in .claude/settings.json",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "agents.session-hooks",
      "concern": "agents",
      "statement": "Claude Code session hooks: SessionStart primes the backlog, Stop flags open work",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "SessionStart runs bd prime; Stop flags in-progress beads",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "secrets.scanner",
      "concern": "secrets",
      "statement": "gitleaks is pinned in mise.toml and the hooks or the gate run it over the changed code, not the whole history",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "gitleaks pinned; run from .config/pre-commit-config.yaml, the gate's `secrets` step",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "workflows.lint",
      "concern": "workflows",
      "statement": "a repo with GitHub workflows pins actionlint in mise.toml and its gate runs it and the pinned-SHA check on `uses:`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 workflow(s); actionlint pinned and run, every `uses:` checked for a SHA",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "layout.stacks-in-own-folders",
      "concern": "layout",
      "statement": "with two code bases the root holds repo-level files only: each lives in backend/ or frontend/ (ADR 0034)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "python-uv in backend/; node in frontend/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.root-files-in-config",
      "concern": "layout",
      "statement": "tool config files sit in .config/ and caches in .cache/, not at the repo root (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "tool config is in .config/ and caches are in .cache/ (nothing at the root could move)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.one-config-per-tool",
      "concern": "layout",
      "statement": "a tool's config is defined once per repo: a project that differs extends the shared base and carries only the delta (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "each tool's config is defined once, or extends a shared base",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.blueprint-parts-in-config",
      "concern": "layout",
      "statement": "the blueprint's rendered parts and the justfile imports of them are in .config/blueprint/, not .blueprint/ (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the rendered parts are in .config/blueprint/ (or the repo renders none)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.no-stale-twin",
      "concern": "layout",
      "statement": "no file sits at an old place while the same file exists at its new place (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no file is left behind at an old place",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.blueprint-toml-in-config",
      "concern": "layout",
      "statement": "the repo's blueprint.toml sits in .config/, not at the repo root (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no blueprint.toml at the root",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.python-pin",
      "concern": "stack/python-uv",
      "statement": ".python-version pins one X.Y, inside every requires-python range",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".python-version 3.12",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.python-range",
      "concern": "stack/python-uv",
      "statement": "requires-python is \">=X.Y\" everywhere, with no upper cap",
      "verdict": "passing",
      "set_up": true,
      "working": false,
      "evidence": "override not-supported until 2027-01-29, decided by owner: onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve (saw: upper bound on requires-python: . (>=3.12,<3.15))",
      "remediation": "drop the cap: \">=X.Y\" only; a cap blocks installs on new Pythons",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.uv-version",
      "concern": "stack/python-uv",
      "statement": "uv's version floor is declared ([tool.uv] required-version)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pyproject.toml: required-version >=0.13.0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.uv-images",
      "concern": "stack/python-uv",
      "statement": "container images install the pinned uv, not the newest",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no image copies uv",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.pyrefly-errors",
      "concern": "stack",
      "statement": "the type checker raises the error kinds that replace a test to `error`: a forgotten await, an Any returned, an unused suppression",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "all 6 kinds are errors: unused-coroutine, explicit-any, no-any-return-explicit, no-any-return-implicit, unused-ignore, unused-type-ignore",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.ruff-rules-kept",
      "concern": "stack",
      "statement": "the ruff rules that replace a test of a known Python trap stay selected: B023, B006, RUF012, PLW0603, PLW2901, A001, F811, ASYNC",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "all 8 are selected: B023, B006, RUF012, PLW0603, PLW2901, A001, F811, ASYNC",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.pure-core-imports",
      "concern": "stack",
      "statement": "a declared pure core imports no ambient module (clock, environment, sockets, randomness): an import-linter forbidden contract says so",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no pure core declared, so nothing to forbid (`[tool.blueprint.verify] pure-core = [...]` declares one)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.platform-typecheck",
      "concern": "stack",
      "statement": "a repo that claims more than one OS type-checks each: mypy --platform <os>, because pyrefly does not apply typeshed's platform gating",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no multi-OS claim (`[tool.blueprint.verify] platforms = [\"win32\", \"linux\"]` makes one)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "tools.pnpm-only",
      "concern": "tools",
      "statement": "a node stack uses pnpm only: no npm or yarn lockfile, packageManager, or recipe",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no npm, yarn file, table, dependency or recipe line; pnpm only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "tools.uv-only",
      "concern": "tools",
      "statement": "a Python stack uses uv only: no pip, poetry or pipenv file, table, or recipe",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no pip, poetry, pipenv file, table, dependency or recipe line; uv only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "tools.pyrefly-only",
      "concern": "tools",
      "statement": "a Python stack type-checks with pyrefly only: no mypy or ty file, table, dependency, or recipe",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no mypy, ty file, table, dependency or recipe line; pyrefly only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "stack.tool-pins",
      "concern": "stack",
      "statement": "every tool the repo runs is pinned exactly in mise.toml and locked in mise.lock",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "16 tools pinned and locked: actionlint 1.7.12, ast-grep 0.51.3, bd 1.3.1, dclint 3.1.0, docker-compose 5.6.0, dockerfmt 0.5.4, gitleaks 8.30.1, hadolint 2.15.1, just 1.58.0, node 24.21.0, pnpm 10.32.1, prek 0.5.5, rg 16.0.0, shellcheck 0.11.0, uv 0.13.0, yamlfmt 0.21.0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.agent-cli-pins",
      "concern": "stack",
      "statement": "mise.toml pins no agent CLI (codex, claude code, opencode, gemini): they update themselves on each machine",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no self-updating agent CLI is pinned",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.mise-no-ranges",
      "concern": "stack",
      "statement": "no mise config in the repo, under any file name, holds `latest` or a version range: mise looks it up over the network",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 mise config file(s), every tool pinned exactly",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.one-owner",
      "concern": "stack",
      "statement": "every pinned fact (Python, .NET SDK, uv) is held by its one owner file, never copied",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "3 facts, each in its one owner file",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.shelf-sources",
      "concern": "stack",
      "statement": "every shelf git source in [tool.uv.sources] shares one tag and one URL spelling, and override-dependencies re-pins no shelf package",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "49 shelf sources at one tag and one spelling",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "agents.instructions",
      "concern": "agents",
      "statement": "AGENTS.md is the only instructions file; there is no CLAUDE.md",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "AGENTS.md is the only instructions file (no CLAUDE.md, .claude/CLAUDE.md or shared CLAUDE.local.md)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "agents.worktrees",
      "concern": "agents",
      "statement": "every agent works in its own git worktree; the worktree folders are git-ignored",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "ignored: .claude/worktrees/, .worktrees/; the rule is in docs/agents/working-with-agents.md",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "agents.worktrees-in-sync",
      "concern": "agents",
      "statement": "the worktree this agent works in merges into main and takes main's changes within a day",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "this is not a linked worktree (other sessions' worktrees: agents.other-worktrees, in the audit)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    }
  ]
}

```

### 03-baseline.stderr

```text
(empty)

```

### 04-lock.txt

```text
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
   Updating https://github.com/yoselabs/shelf (blueprint-v0.43.7)
    Updated https://github.com/yoselabs/shelf (bb6283a7fb9c1fb8a197771cae779c13633bd894)
Resolved 225 packages in 1m 02s
Updated a2effect v0.6.0 (b70cfc8a) -> v0.6.0 (bb6283a7)
Updated any-agent v0.24.0 (b70cfc8a) -> v0.31.0 (bb6283a7)
Updated any-agent-session v0.1.0 (b70cfc8a) -> v0.1.0 (bb6283a7)
Updated any-failure-fp v0.1.0 (b70cfc8a) -> v0.1.0 (bb6283a7)
Updated any-file v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated any-frontmatter v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated any-knowledge v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated any-lease v0.6.0 (b70cfc8a) -> v0.6.0 (bb6283a7)
Updated any-llm v0.13.0 (b70cfc8a) -> v0.13.0 (bb6283a7)
Updated any-markdown v0.8.0 (b70cfc8a) -> v0.8.0 (bb6283a7)
Updated any-objectstore v0.1.2 (b70cfc8a) -> v0.1.2 (bb6283a7)
Updated any-proc v0.6.0 (b70cfc8a) -> v0.6.0 (bb6283a7)
Updated any-work v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)
Updated anyembed v0.6.0 (b70cfc8a) -> v0.6.0 (bb6283a7)
Updated app-dirs v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)
Updated asgi-gate v0.5.0 (b70cfc8a) -> v0.5.0 (bb6283a7)
Updated async-scope v0.5.0 (b70cfc8a) -> v0.5.0 (bb6283a7)
Updated atomic-io v0.5.0 (b70cfc8a) -> v0.5.0 (bb6283a7)
Updated bdd-tags v0.1.1 (b70cfc8a) -> v0.1.1 (bb6283a7)
Updated blueprint v0.43.4 (b70cfc8a) -> v0.43.7 (bb6283a7)
Updated child-env v0.5.0 (b70cfc8a) -> v0.5.0 (bb6283a7)
Updated content-digest v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated convert-md v0.12.0 (b70cfc8a) -> v0.12.0 (bb6283a7)
Updated dir-trust v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)
Updated due-schedule v0.1.0 (b70cfc8a) -> v0.1.0 (bb6283a7)
Updated event-bus v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated fts-query v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated gate-runner v0.14.0 (b70cfc8a) -> v0.14.0 (bb6283a7)
Updated gate-runner-python v0.4.1 (b70cfc8a) -> v0.4.1 (bb6283a7)
Updated git-porcelain v0.32.0 (b70cfc8a) -> v0.32.0 (bb6283a7)
Updated json-match v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated jsonl-log v0.9.0 (b70cfc8a) -> v0.9.0 (bb6283a7)
Updated launchd-agent v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)
Updated lean-wire v0.5.0 (b70cfc8a) -> v0.6.0 (bb6283a7)
Updated llm-wobble v0.7.0 (b70cfc8a) -> v0.7.0 (bb6283a7)
Updated managed-region v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated mcp-bridge v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated mcp-call v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated mcp-clients v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)
Updated mcp-steps v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated page-tsv v0.7.0 (b70cfc8a) -> v0.7.0 (bb6283a7)
Updated partial-time v0.1.0 (b70cfc8a) -> v0.1.0 (bb6283a7)
Updated path-pattern v0.1.0 (b70cfc8a) -> v0.1.0 (bb6283a7)
Updated plugin-surface v0.2.0 (b70cfc8a) -> v0.2.0 (bb6283a7)
Updated process-lock v0.6.0 (b70cfc8a) -> v0.6.0 (bb6283a7)
Updated settings-base v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated sqlite-sidecar v0.4.0 (b70cfc8a) -> v0.4.0 (bb6283a7)
Updated sqlite-store v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)
Updated stream-proc v0.20.0 (b70cfc8a) -> v0.20.0 (bb6283a7)
Updated verb-cli v0.8.0 (b70cfc8a) -> v0.8.0 (bb6283a7)
Updated verbs v0.4.0 (b70cfc8a) -> v0.5.0 (bb6283a7)
Updated yaml-merge v0.3.0 (b70cfc8a) -> v0.3.0 (bb6283a7)

```

### 05-sync.txt

```text
Resolved 225 packages in 4ms
   Building a2kay @ file:///private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay/backend
   Building convert-md @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/convert-md
   Building any-knowledge @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-knowledge
   Building bdd-tags @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/bdd-tags
   Building a2effect @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/a2effect
   Building gate-runner-python @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/gate-runner-python
   Building json-match @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/json-match
   Building gate-runner @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/gate-runner
   Building any-file @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-file
   Building any-frontmatter @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-frontmatter
   Building mcp-steps @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-steps
   Building any-llm @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-llm
   Building any-markdown @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-markdown
   Building any-objectstore @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-objectstore
   Building any-proc @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-proc
   Building anyembed @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/anyembed
   Building any-work @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-work
      Built bdd-tags @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/bdd-tags
   Building asgi-gate @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/asgi-gate
      Built convert-md @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/convert-md
      Built a2kay @ file:///private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay/backend
   Building content-digest @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/content-digest
   Building dir-trust @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/dir-trust
      Built any-knowledge @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-knowledge
   Building due-schedule @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/due-schedule
   Building event-bus @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/event-bus
   Building fts-query @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/fts-query
      Built gate-runner-python @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/gate-runner-python
   Building jsonl-log @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/jsonl-log
      Built a2effect @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/a2effect
      Built json-match @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/json-match
   Building git-porcelain @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/git-porcelain
   Building launchd-agent @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/launchd-agent
      Built mcp-steps @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-steps
      Built any-frontmatter @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-frontmatter
   Building lean-wire @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/lean-wire
      Built any-file @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-file
      Built gate-runner @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/gate-runner
   Building llm-wobble @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/llm-wobble
   Building managed-region @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/managed-region
   Building mcp-bridge @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-bridge
   Building mcp-call @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-call
   Building mcp-clients @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-clients
   Building page-tsv @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/page-tsv
   Building partial-time @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/partial-time
   Building path-pattern @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/path-pattern
      Built any-llm @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-llm
   Building plugin-surface @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/plugin-surface
      Built any-objectstore @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-objectstore
   Building settings-base @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/settings-base
      Built any-proc @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-proc
      Built any-markdown @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-markdown
   Building sqlite-sidecar @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/sqlite-sidecar
      Built anyembed @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/anyembed
      Built any-work @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-work
   Building verb-cli @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/verb-cli
   Building verbs @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/verbs
      Built asgi-gate @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/asgi-gate
   Building yaml-merge @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/yaml-merge
   Building any-agent-session @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-agent-session
   Building any-lease @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-lease
   Building any-failure-fp @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-failure-fp
      Built content-digest @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/content-digest
   Building sqlite-store @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/sqlite-store
      Built fts-query @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/fts-query
      Built dir-trust @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/dir-trust
      Built due-schedule @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/due-schedule
      Built event-bus @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/event-bus
      Built launchd-agent @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/launchd-agent
      Built jsonl-log @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/jsonl-log
      Built managed-region @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/managed-region
      Built llm-wobble @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/llm-wobble
      Built lean-wire @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/lean-wire
      Built git-porcelain @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/git-porcelain
      Built mcp-clients @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-clients
      Built mcp-call @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-call
      Built mcp-bridge @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-bridge
      Built path-pattern @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/path-pattern
      Built sqlite-sidecar @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/sqlite-sidecar
      Built partial-time @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/partial-time
      Built plugin-surface @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/plugin-surface
      Built settings-base @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/settings-base
      Built page-tsv @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/page-tsv
      Built yaml-merge @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/yaml-merge
      Built any-agent-session @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-agent-session
      Built verb-cli @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/verb-cli
      Built any-failure-fp @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-failure-fp
      Built any-lease @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-lease
      Built verbs @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/verbs
      Built sqlite-store @ git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/sqlite-store
Prepared 45 packages in 6.75s
Uninstalled 53 packages in 158ms
Installed 53 packages in 170ms
 - a2effect==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/a2effect)
 + a2effect==0.6.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/a2effect)
 ~ a2kay==0.1.0 (from file:///private/tmp/claude-501/s/934900331124/scratchpad/clones/a2kay/backend)
 - any-agent==0.24.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-agent)
 + any-agent==0.31.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-agent)
 - any-agent-session==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-agent-session)
 + any-agent-session==0.1.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-agent-session)
 - any-failure-fp==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-failure-fp)
 + any-failure-fp==0.1.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-failure-fp)
 - any-file==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-file)
 + any-file==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-file)
 - any-frontmatter==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-frontmatter)
 + any-frontmatter==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-frontmatter)
 - any-knowledge==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-knowledge)
 + any-knowledge==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-knowledge)
 - any-lease==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-lease)
 + any-lease==0.6.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-lease)
 - any-llm==0.13.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-llm)
 + any-llm==0.13.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-llm)
 - any-markdown==0.8.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-markdown)
 + any-markdown==0.8.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-markdown)
 - any-objectstore==0.1.2 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-objectstore)
 + any-objectstore==0.1.2 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-objectstore)
 - any-proc==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-proc)
 + any-proc==0.6.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-proc)
 - any-work==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/any-work)
 + any-work==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/any-work)
 - anyembed==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/anyembed)
 + anyembed==0.6.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/anyembed)
 - app-dirs==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/app-dirs)
 + app-dirs==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/app-dirs)
 - asgi-gate==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/asgi-gate)
 + asgi-gate==0.5.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/asgi-gate)
 - async-scope==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/async-scope)
 + async-scope==0.5.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/async-scope)
 - atomic-io==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/atomic-io)
 + atomic-io==0.5.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/atomic-io)
 - bdd-tags==0.1.1 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/bdd-tags)
 + bdd-tags==0.1.1 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/bdd-tags)
 - blueprint==0.43.4 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/blueprint)
 + blueprint==0.43.7 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/blueprint)
 - child-env==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/child-env)
 + child-env==0.5.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/child-env)
 - content-digest==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/content-digest)
 + content-digest==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/content-digest)
 - convert-md==0.12.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/convert-md)
 + convert-md==0.12.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/convert-md)
 - dir-trust==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/dir-trust)
 + dir-trust==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/dir-trust)
 - due-schedule==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/due-schedule)
 + due-schedule==0.1.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/due-schedule)
 - event-bus==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/event-bus)
 + event-bus==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/event-bus)
 - fts-query==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/fts-query)
 + fts-query==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/fts-query)
 - gate-runner==0.14.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/gate-runner)
 + gate-runner==0.14.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/gate-runner)
 - gate-runner-python==0.4.1 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/gate-runner-python)
 + gate-runner-python==0.4.1 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/gate-runner-python)
 - git-porcelain==0.32.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/git-porcelain)
 + git-porcelain==0.32.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/git-porcelain)
 - json-match==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/json-match)
 + json-match==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/json-match)
 - jsonl-log==0.9.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/jsonl-log)
 + jsonl-log==0.9.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/jsonl-log)
 - launchd-agent==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/launchd-agent)
 + launchd-agent==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/launchd-agent)
 - lean-wire==0.5.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/lean-wire)
 + lean-wire==0.6.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/lean-wire)
 - llm-wobble==0.7.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/llm-wobble)
 + llm-wobble==0.7.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/llm-wobble)
 - managed-region==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/managed-region)
 + managed-region==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/managed-region)
 - mcp-bridge==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-bridge)
 + mcp-bridge==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-bridge)
 - mcp-call==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-call)
 + mcp-call==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-call)
 - mcp-clients==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-clients)
 + mcp-clients==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-clients)
 - mcp-steps==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/mcp-steps)
 + mcp-steps==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/mcp-steps)
 - page-tsv==0.7.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/page-tsv)
 + page-tsv==0.7.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/page-tsv)
 - partial-time==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/partial-time)
 + partial-time==0.1.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/partial-time)
 - path-pattern==0.1.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/path-pattern)
 + path-pattern==0.1.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/path-pattern)
 - plugin-surface==0.2.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/plugin-surface)
 + plugin-surface==0.2.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/plugin-surface)
 - process-lock==0.6.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/process-lock)
 + process-lock==0.6.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/process-lock)
 - settings-base==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/settings-base)
 + settings-base==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/settings-base)
 - sqlite-sidecar==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/sqlite-sidecar)
 + sqlite-sidecar==0.4.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/sqlite-sidecar)
 - sqlite-store==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/sqlite-store)
 + sqlite-store==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/sqlite-store)
 - stream-proc==0.20.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/stream-proc)
 + stream-proc==0.20.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/stream-proc)
 - verb-cli==0.8.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/verb-cli)
 + verb-cli==0.8.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/verb-cli)
 - verbs==0.4.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/verbs)
 + verbs==0.5.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/verbs)
 - yaml-merge==0.3.0 (from git+https://github.com/yoselabs/shelf@b70cfc8a70978abc395c297f5a9e2ada08ca4a26#subdirectory=packages/yaml-merge)
 + yaml-merge==0.3.0 (from git+https://github.com/yoselabs/shelf@bb6283a7fb9c1fb8a197771cae779c13633bd894#subdirectory=packages/yaml-merge)

```

### 06-render.txt

```text
(empty)

```

### 07-upgrade.json

```json
{
  "profile": {
    "kind": "application",
    "surfaces": [
      "cli",
      "mcp-server",
      "http-server"
    ],
    "traits": [
      "stores-data",
      "llm-backed"
    ],
    "stacks": [
      "python-uv",
      "compose",
      "dockerfile",
      "node"
    ],
    "tracker": "beads"
  },
  "overrides": [
    {
      "id": "detection",
      "scope": "packaging/macos/build_app.sh",
      "reason": "macOS-only tool the owner runs by hand; nothing in the gate can execute it",
      "decided_by": "owner",
      "expires": "2027-04-12",
      "adr": "",
      "problem": null
    },
    {
      "id": "detection",
      "scope": "tools/owner_install/update.sh",
      "reason": "macOS-only tool the owner runs by hand; nothing in the gate can execute it",
      "decided_by": "owner",
      "expires": "2027-04-12",
      "adr": "",
      "problem": null
    },
    {
      "id": "stack.python-uv.python-range",
      "scope": "",
      "reason": "onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve",
      "decided_by": "owner",
      "expires": "2027-01-29",
      "adr": "",
      "problem": null
    },
    {
      "id": "gate.no-ci",
      "scope": ".github/workflows/image.yml",
      "reason": "image build and homelab deploy on every push to main (ADR 0094); no check runs in it",
      "decided_by": "owner",
      "expires": "2027-05-28",
      "adr": "",
      "problem": null
    }
  ],
  "notices": [],
  "facts_and_evidence": {
    "facts": [
      {
        "claim": "cli",
        "where": "backend/pyproject.toml:137",
        "status": "awaiting judgement"
      }
    ],
    "evidence": [
      {
        "claim": "mcp-server",
        "where": "backend/pyproject.toml:76",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "http-server",
        "where": "backend/pyproject.toml:80",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "stores-data",
        "where": "backend/pyproject.toml:56",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "llm-backed",
        "where": "backend/pyproject.toml:37",
        "confidence": "low",
        "status": "accepted"
      },
      {
        "claim": "stores-data",
        "where": "deploy/compose.yml:41",
        "confidence": "low",
        "status": "accepted"
      }
    ]
  },
  "set_hash": "3bda77f93519",
  "problems": [],
  "rows": [
    {
      "id": "secrets.encrypted",
      "concern": "secrets",
      "statement": "every sops file in git is encrypted: sops markers on every value, no plaintext line",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no sops files and no .sops.yaml: this repo seals no secrets",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "secrets.rule-coverage",
      "concern": "secrets",
      "statement": "every sops file matches a creation_rules path_regex in .sops.yaml",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no sops files and no .sops.yaml: this repo seals no secrets",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "stack.python-uv.cli-help-tested",
      "concern": "stack/python-uv",
      "statement": "every console script and directly run script has a test that runs it with --help (ADR 0025)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 console script(s) and 11 directly run script(s), each run with --help by a test",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.profile",
      "concern": "stack/python-uv",
      "statement": "the shelf has a profile for python-uv: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "evidenced profile: toolchain: uv, with a committed lockfile and a declared Python range · formatter: ruff format · linter: ruff check, the shelf's rule set · types: pyrefly, strict preset · spelling: codespell · dependencies: deptry (unused, missing, transitive) · tests: pytest, strict markers · coverage: pytest-cov with a floor · architecture: import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each · hooks: prek runs `blueprint gate hook` on the staged files: secret scan, guard, preset drift, ruff check and format --check · stdlib-shadow: blueprint's `stdlib-shadow` step: no tracked `*.py` file or package folder is named like a standard library module where a script run puts it first on sys.path (`scripts/queue.py` broke 729 jobs: `module 'queue' has no attribute 'SimpleQueue'`); the repo's reasoned exceptions, each with an optional `until`, are `.config/stdlib-shadow/allow.toml` · dep-audit: blueprint's `dep-audit` step: pip-audit (a dev dependency, pinned by uv.lock) over the exported lock; a known vulnerability fails unless `.config/dep-audit/exceptions.toml` allows it with a reason and an `until` date, and an entry no longer needed fails too; python-uv detected from backend/pyproject.toml, backend/uv.lock; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.toolchain",
      "concern": "stack/python-uv",
      "statement": "python-uv toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "uv, with a committed lockfile and a declared Python range, run by the gate (`uv lock --check`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.formatter",
      "concern": "stack/python-uv",
      "statement": "python-uv formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint`, which runs `ruff format --check` over the repo's [tool.blueprint.gate] paths, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.linter",
      "concern": "stack/python-uv",
      "statement": "python-uv linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint`, which runs `ruff check` over the repo's [tool.blueprint.gate] paths, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.types",
      "concern": "stack/python-uv",
      "statement": "python-uv types: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pyrefly, strict preset, run by the gate (`pyrefly check`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.dependencies",
      "concern": "stack/python-uv",
      "statement": "python-uv dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "deptry (unused, missing, transitive), run by the gate (`deptry`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.tests",
      "concern": "stack/python-uv",
      "statement": "python-uv tests: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pytest, strict markers; the gate reaches a test runner",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.coverage",
      "concern": "stack/python-uv",
      "statement": "python-uv coverage: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate test-all`: `[tool.blueprint.test] floor`, then `[tool.coverage.report] fail_under`, then 65, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.spelling",
      "concern": "stack/python-uv",
      "statement": "python-uv spelling: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint`, which runs ruff and codespell over the repo's [tool.blueprint.gate] paths, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.architecture",
      "concern": "stack/python-uv",
      "statement": "python-uv architecture: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each, run by the gate (`lint-imports`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.hooks",
      "concern": "stack/python-uv",
      "statement": "python-uv hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek runs `blueprint gate hook` on the staged files: secret scan, guard, preset drift, ruff check and format --check",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.stdlib-shadow",
      "concern": "stack/python-uv",
      "statement": "python-uv stdlib-shadow: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's `stdlib-shadow` step: no tracked `*.py` file or package folder is named like a standard library module where a script run puts it first on sys.path (`scripts/queue.py` broke 729 jobs: `module 'queue' has no attribute 'SimpleQueue'`); the repo's reasoned exceptions, each with an optional `until`, are `.config/stdlib-shadow/allow.toml`, run by the gate (`blueprint.stdlib_shadow`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.dep-audit",
      "concern": "stack/python-uv",
      "statement": "python-uv dep-audit: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's `dep-audit` step: pip-audit (a dev dependency, pinned by uv.lock) over the exported lock; a known vulnerability fails unless `.config/dep-audit/exceptions.toml` allows it with a reason and an `until` date, and an entry no longer needed fails too, run by the gate (`blueprint.dep_audit`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.compose.profile",
      "concern": "stack/compose",
      "statement": "the shelf has a profile for compose: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile: formatter: yamlfmt 0.21.0 (google/yamlfmt; mise `yamlfmt`, pinned) `-lint` over hand-written compose files, with a committed .yamlfmt.yaml (`formatter: {type: basic, retain_line_breaks_single: true}`). Seen red on a planted badly indented file (exit 1) and green after `yamlfmt` rewrote it (exit 0); comments are kept (comment count unchanged on all 19 homelab stacks/*/compose.yml) but trailing comments are re-spaced to one space, so hand-aligned comment columns are lost. Prettier 3.6.2 behaves the same and also expands flow lists `[..]` into block form (201 diff lines against yamlfmt's 116). Generated compose (homelab hosts/*/rendered, 20 of 20 files not clean) is not formatted: the renderer is its formatter, and it is changed at its source · linter: dclint 3.1.0 (zavoloklom/docker-compose-linter, npm `dclint`, pinned) with `--max-warnings 0` and a committed .dclintrc listing every disabled rule with a reason; on top of Docker's own schema check (the types row). Seen red on a planted file: no-unbound-port-interfaces and service-image-require-explicit-tag are errors (exit 1); on real files the default exit code is 0 even with warnings, so --max-warnings 0 is what makes the gate fail. It does NOT flag `privileged: true` (no such rule), so the policy row below carries that. Watch item: last release 2025-07-24 and last non-CI commit 2025-09; not abandoned yet (issues still opened 2026-04), but if it goes a full year without a release the role passes to a conftest policy. Dockerfiles beside the compose files are the dockerfile stack's (its linter row: hadolint) · types: `docker compose -f <file> config --no-interpolate -q` per compose file: Docker's own schema validation (unknown keys, wrong types), no environment needed. Seen red on a planted unknown key (`additional properties 'bogus_key' not allowed`) and on a wrong type (`restart must be a string`), green on three real stacks. Without --no-interpolate the command fails on any `${VAR:?}` (homelab: A2WEB_ZYTE_KEY missing) and warns on every unset ${VAR}; homelab's own tools/doctor.py instead fills each referenced variable with a placeholder so types are checked after interpolation, which is stricter and also acceptable · dependencies: every `image:` is `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine): `docker compose -f <file> config --no-interpolate --format json | jq -e '[.services[].image // empty | select(test(\"@sha256:[0-9a-f]{64}$\") | not)] | length == 0'`. Seen red on a planted `nginx:latest`, green on two real stacks; homelab has 0 unpinned images across its 19 files and already enforces the same rule in tools/doctor.py (DIGEST_RE), which CI runs but `just check` does not. Staying current is a separate, reported job (homelab: tools/check-updates.py, read-only report of images behind upstream) so a pin never means a frozen stack · tests: two static checks over what is deployed, because a stack smoke (`docker compose up --wait`) needs a daemon and the stacks' secrets. (1) healthcheck policy: every service has a healthcheck (conftest rule in the compose-policy recipe), because the deploy waits on health; seen red on a planted file and on 8 real homelab services (cadvisor, vector x2 hosts, openobserve, keys, qbittorrent-mcp, oauth2-proxy), exit 1. (2) a pytest over the deploy bundle: build the bundle and assert each tracked executable file ships executable (the 2026-10-01 abiotic-factor incident: a 0644 start script crash-looped). Seen red (exit 1) on a planted mode-644 start script and green at 755; homelab's existing 44 deploy tests stayed GREEN on the same plant, so they do not cover it · spelling: typos (crate-ci) or codespell with a committed config; it reads comments and service names in compose files · architecture: conftest 0.71.1 (OPA 1.21.1; mise `conftest`, pinned) with policy/compose.rego (recipe `compose-policy`), run on the compose YAML directly: `conftest test --combine --policy policy .config/blueprint.toml $(git ls-files 'hosts/*/rendered/*/compose.y*ml')` (--combine hands the policy the compose files and blueprint.toml together; conftest 0.71.1 loads only .json/.yaml through `--data`, so the TOML is an input, not `data.override`); no Docker CLI or `compose config` needed. Five deny rules: privileged, network_mode: host, docker socket mount (short and long volume syntax), a published port with no host IP (short and long syntax), a service on no declared network (no `networks:` key, or a name absent from top-level `networks:`). An exception is an `[[override]]` in .config/blueprint.toml (the one override format): `id = \"compose.<rule>\"` (privileged, host_network, docker_socket, unbound_port, default_network, healthcheck), `scope = \"service:<name>\"`, a reason, `decided_by`, and `expires` or `adr`; a blank reason or an expired date does not count. It sits outside the compose files, so recording an exemption recreates no container (homelab 2026-10: a per-service key would have redeployed 19 placements). The old `x-policy-exempt` key still excuses, with a conftest warning that names the override to write; a run without `--combine` warns too and reads no overrides. Seen green on a clean planted file (exit 0), red on 6 of 6 planted violations (exit 1; the exempted 7th service passed), and the rego unit tests pass (`conftest verify`). On homelab's 20 rendered files it reports 34 findings (privileged and host network: cadvisor/node-exporter/vector/victoria x2 hosts; docker.sock: traefik, vector, game-ops logs; unbound ports: traefik 80, game UDP ports; no network: 16 services), all of which homelab accepts today through stack.toml allow entries, so adopting means copying those into `[[override]]` entries. The caveat: it reads the file as written, so `${VAR}`-built ports and multi-file merges (compose.override) are not resolved; run it on the merged `config --format json` where those exist · hooks: prek per commit on staged compose files: docker compose config --no-interpolate, dclint, and the digest-pin filter; provisional: written, not yet proven in a second repo; compose detected from deploy/compose.yml; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.toolchain",
      "concern": "stack/compose",
      "statement": "compose toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "Compose has no language or SDK version: the top-level `version:` key is obsolete, and the engine and compose plugin are properties of the host (homelab: the NixOS docker module in the pinned nixpkgs). Image digests are the lockfile; see the dependencies row",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.formatter",
      "concern": "stack/compose",
      "statement": "compose formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "yamlfmt 0.21.0 (google/yamlfmt; mise `yamlfmt`, pinned) `-lint` over hand-written compose files, with a committed .yamlfmt.yaml (`formatter: {type: basic, retain_line_breaks_single: true}`). Seen red on a planted badly indented file (exit 1) and green after `yamlfmt` rewrote it (exit 0); comments are kept (comment count unchanged on all 19 homelab stacks/*/compose.yml) but trailing comments are re-spaced to one space, so hand-aligned comment columns are lost. Prettier 3.6.2 behaves the same and also expands flow lists `[..]` into block form (201 diff lines against yamlfmt's 116). Generated compose (homelab hosts/*/rendered, 20 of 20 files not clean) is not formatted: the renderer is its formatter, and it is changed at its source, run by the gate (`yamlfmt`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.linter",
      "concern": "stack/compose",
      "statement": "compose linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "dclint 3.1.0 (zavoloklom/docker-compose-linter, npm `dclint`, pinned) with `--max-warnings 0` and a committed .dclintrc listing every disabled rule with a reason; on top of Docker's own schema check (the types row). Seen red on a planted file: no-unbound-port-interfaces and service-image-require-explicit-tag are errors (exit 1); on real files the default exit code is 0 even with warnings, so --max-warnings 0 is what makes the gate fail. It does NOT flag `privileged: true` (no such rule), so the policy row below carries that. Watch item: last release 2025-07-24 and last non-CI commit 2025-09; not abandoned yet (issues still opened 2026-04), but if it goes a full year without a release the role passes to a conftest policy. Dockerfiles beside the compose files are the dockerfile stack's (its linter row: hadolint), run by the gate (`dclint`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.types",
      "concern": "stack/compose",
      "statement": "compose types: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`docker compose -f <file> config --no-interpolate -q` per compose file: Docker's own schema validation (unknown keys, wrong types), no environment needed. Seen red on a planted unknown key (`additional properties 'bogus_key' not allowed`) and on a wrong type (`restart must be a string`), green on three real stacks. Without --no-interpolate the command fails on any `${VAR:?}` (homelab: A2WEB_ZYTE_KEY missing) and warns on every unset ${VAR}; homelab's own tools/doctor.py instead fills each referenced variable with a placeholder so types are checked after interpolation, which is stricter and also acceptable, run by the gate (`config --no-interpolate`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.dependencies",
      "concern": "stack/compose",
      "statement": "compose dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered `images` step (`[tool.blueprint.gate] image-pins = true`) runs `blueprint.compose_pins` over every tracked compose file, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.tests",
      "concern": "stack/compose",
      "statement": "compose tests: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "not applicable here: it applies to the repo is deployed: a classified deployed trait, and none is found",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.spelling",
      "concern": "stack/compose",
      "statement": "compose spelling: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint` or `gate spell`, which run codespell (its `[tool.codespell]` config is the repo's), run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.architecture",
      "concern": "stack/compose",
      "statement": "compose architecture: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "not applicable here: it applies to the repo is deployed: a classified deployed trait, and none is found",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.compose.hooks",
      "concern": "stack/compose",
      "statement": "compose hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek per commit on staged compose files: docker compose config --no-interpolate, dclint, and the digest-pin filter",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.profile",
      "concern": "stack/dockerfile",
      "statement": "the shelf has a profile for dockerfile: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile: formatter: dockerfmt 0.5.4 (reteps/dockerfmt, mise `aqua:reteps/dockerfmt`, pinned) as `dockerfmt --check -n <file>` per tracked Dockerfile (the default indent, 4); `-w -n` rewrites. It formats directives and the shell inside RUN (shfmt). Seen red (exit 1, no diff printed: it prints `<file> is not formatted`) on a planted file (lower-case keywords, blank runs) and on 5 of 5 real Dockerfiles from three repos (5 to 55 changed lines each: indent of continued lines, `&&` aligned, `> file` to `>file`, a RUN --mount line split); green (exit 0) on all of them after `-w`, and a second `-w` changes nothing (idempotent). Maintained: v0.5.4 released 2026-06-27, 4 open issues. dockerfile-utils (last release 2025-07) and prettier-plugin-dockerfile (no such npm package found) are out. Adopting is a one-time reformat of every Dockerfile; a repo that will not reformat keeps `untested` rather than a gate that is red from day one · linter: hadolint 2.15.1 (hadolint/hadolint; mise `hadolint`, pinned) over every tracked Dockerfile, with a committed .hadolint.yaml. Exit 1 on any warning (the default threshold); seen red on four real files (DL3008 apt pin, DL4006 pipefail, DL3013 pip pin, DL3022 COPY --from a named build context) and on a planted `FROM ubuntu:latest` with a bare `apt-get install` (DL3007, DL3008, DL3014, DL3015). Never `--failure-threshold error`: it passed a file with real warnings · dependencies: every FROM, `COPY --from=<image>` and `RUN --mount=from=<image>` is `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine; hadolint DL3006/DL3007 force a tag, never a digest), judged by the `dockerfile-pins` recipe (stdlib, no network). Exempt: `scratch`, an earlier stage alias, a stage number, and a bare name in COPY --from (a `--build-context`, e.g. `--from=shelf`). An ARG default before the first FROM is substituted; an ARG with no default is a finding. Seen red (exit 1) on a planted file (`:latest`, a bare `nginx`, an ARG-built `python:${PY}-slim`, a `COPY --from=uv:0.13.0`) and on 9 real unpinned references in 4 Dockerfiles; green (exit 0) on homelab's images/devbox (digest-pinned) and on a planted file of pinned forms. The digest to write comes from `crane digest <image:tag>` (network; seen: exit 0, one sha256 line). Keeping a pin from freezing a shipped image is the ship-updater row's · tests: every image is built by the gate (a Dockerfile nothing builds is untested, and a build that breaks is found at the deploy). A test image the gate builds (a2kay's scripts/prune/test.Dockerfile, the shelf's tools/gate/gate.Dockerfile) is exercised by that gate: a recipe `just check` reaches names its path (`docker build -f <path>`). Each Dockerfile is judged on its own: a `docker build` line in the gate names its path (`docker build -f <path>`). `docker build --check -f <path>` counts: BuildKit parses and lints the file in about a second and runs no layer, so a failing `RUN` is found only by a full build; a path in a comment or an `echo` counts for nothing. · hooks: prek hook per commit on staged Dockerfiles: hadolint · ship-updater: a pinned base image does not freeze a shipped image: an updater proposes the digest bumps, Dependabot's docker ecosystem (built into GitHub; whether it reads a `*.Dockerfile` name is not verified, so its first PR is the check), Renovate `pinDigests`, or the repo's own report of images behind upstream (homelab: tools/check-updates.py); provisional: written, not yet proven in a second repo; dockerfile detected from deploy/Dockerfile; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.toolchain",
      "concern": "stack/dockerfile",
      "statement": "dockerfile toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "a Dockerfile has no language version of its own; base images and tool images (`COPY --from=ghcr.io/astral-sh/uv:<ver>`) are pinned in the dependencies row, and a python-uv repo's uv-ci row checks the uv one",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.formatter",
      "concern": "stack/dockerfile",
      "statement": "dockerfile formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "dockerfmt 0.5.4 (reteps/dockerfmt, mise `aqua:reteps/dockerfmt`, pinned) as `dockerfmt --check -n <file>` per tracked Dockerfile (the default indent, 4); `-w -n` rewrites. It formats directives and the shell inside RUN (shfmt). Seen red (exit 1, no diff printed: it prints `<file> is not formatted`) on a planted file (lower-case keywords, blank runs) and on 5 of 5 real Dockerfiles from three repos (5 to 55 changed lines each: indent of continued lines, `&&` aligned, `> file` to `>file`, a RUN --mount line split); green (exit 0) on all of them after `-w`, and a second `-w` changes nothing (idempotent). Maintained: v0.5.4 released 2026-06-27, 4 open issues. dockerfile-utils (last release 2025-07) and prettier-plugin-dockerfile (no such npm package found) are out. Adopting is a one-time reformat of every Dockerfile; a repo that will not reformat keeps `untested` rather than a gate that is red from day one, run by the gate (`dockerfmt`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.linter",
      "concern": "stack/dockerfile",
      "statement": "dockerfile linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "hadolint 2.15.1 (hadolint/hadolint; mise `hadolint`, pinned) over every tracked Dockerfile, with a committed .hadolint.yaml. Exit 1 on any warning (the default threshold); seen red on four real files (DL3008 apt pin, DL4006 pipefail, DL3013 pip pin, DL3022 COPY --from a named build context) and on a planted `FROM ubuntu:latest` with a bare `apt-get install` (DL3007, DL3008, DL3014, DL3015). Never `--failure-threshold error`: it passed a file with real warnings, run by the gate (`hadolint`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.types",
      "concern": "stack/dockerfile",
      "statement": "dockerfile types: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "hadolint's parser is the static check (a syntax error is exit 1); the build itself needs a daemon",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.dependencies",
      "concern": "stack/dockerfile",
      "statement": "dockerfile dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every FROM, `COPY --from=<image>` and `RUN --mount=from=<image>` is `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine; hadolint DL3006/DL3007 force a tag, never a digest), judged by the `dockerfile-pins` recipe (stdlib, no network). Exempt: `scratch`, an earlier stage alias, a stage number, and a bare name in COPY --from (a `--build-context`, e.g. `--from=shelf`). An ARG default before the first FROM is substituted; an ARG with no default is a finding. Seen red (exit 1) on a planted file (`:latest`, a bare `nginx`, an ARG-built `python:${PY}-slim`, a `COPY --from=uv:0.13.0`) and on 9 real unpinned references in 4 Dockerfiles; green (exit 0) on homelab's images/devbox (digest-pinned) and on a planted file of pinned forms. The digest to write comes from `crane digest <image:tag>` (network; seen: exit 0, one sha256 line). Keeping a pin from freezing a shipped image is the ship-updater row's, run by the gate (`check_dockerfile_pins`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.tests",
      "concern": "stack/dockerfile",
      "statement": "dockerfile tests: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every image is built by the gate (a Dockerfile nothing builds is untested, and a build that breaks is found at the deploy). A test image the gate builds (a2kay's scripts/prune/test.Dockerfile, the shelf's tools/gate/gate.Dockerfile) is exercised by that gate: a recipe `just check` reaches names its path (`docker build -f <path>`). Each Dockerfile is judged on its own: a `docker build` line in the gate names its path (`docker build -f <path>`). `docker build --check -f <path>` counts: BuildKit parses and lints the file in about a second and runs no layer, so a failing `RUN` is found only by a full build; a path in a comment or an `echo` counts for nothing.",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.spelling",
      "concern": "stack/dockerfile",
      "statement": "dockerfile spelling: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "the repo-wide spell check (the main stack's spelling row) reads Dockerfile comments; there is nothing Dockerfile-specific to spell",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.architecture",
      "concern": "stack/dockerfile",
      "statement": "dockerfile architecture: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "an image has no layers of code to keep apart; multi-stage builds are hadolint's and the build's concern",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.hooks",
      "concern": "stack/dockerfile",
      "statement": "dockerfile hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek hook per commit on staged Dockerfiles: hadolint",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.dockerfile.ship-updater",
      "concern": "stack/dockerfile",
      "statement": "dockerfile ship-updater: the profile's tool is set up and run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "not applicable here: it applies to the repo ships an image: a classified ships-image trait and a Dockerfile, and none is found",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.node.profile",
      "concern": "stack/node",
      "statement": "the shelf has a profile for node: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile: toolchain: a declared Node range (`engines.node`) and package manager (`packageManager`), one lockfile committed, installed with the lockfile frozen · formatter: Biome (format and lint in one binary, one config) · linter: Biome recommended rules raised to errors; type-aware rules through tsc, not a second linter · types: TypeScript `strict` with noUncheckedIndexedAccess, `tsc --noEmit` in the gate · dependencies: knip (unused and missing dependencies, unused exports); versions pinned by the lockfile · tests: vitest, headless, run once (not in watch mode) · coverage: vitest coverage with thresholds that fail the run (any runner whose gate enforces a floor) · spelling: typos (crate-ci) or codespell with a committed config · architecture: dependency-cruiser: forbidden-edge rules between folders and workspace packages, no circular dependencies, one .dependency-cruiser.cjs · hooks: prek runs biome and typos on staged files (pre-commit); just check on pre-push · dep-audit: blueprint's `dep-audit` step: `pnpm audit --json` over the lockfile (no install); an advisory at or above the floor (`level` in `.config/dep-audit/node.toml`, default moderate) fails unless that file allows it with a reason and an `until` date, and an entry no longer needed fails too; offline it says so and passes without recording the tree as green; provisional: written, not yet proven in a second repo; node detected from frontend/package.json; ignored paths: packaging/macos/build_app.sh, tools/owner_install/update.sh",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.toolchain",
      "concern": "stack/node",
      "statement": "node toolchain: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "a declared Node range (`engines.node`) and package manager (`packageManager`), one lockfile committed, installed with the lockfile frozen, run by the gate (`--frozen-lockfile`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.formatter",
      "concern": "stack/node",
      "statement": "node formatter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "Biome (format and lint in one binary, one config), run by the gate (`biome ci`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.linter",
      "concern": "stack/node",
      "statement": "node linter: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "Biome recommended rules raised to errors; type-aware rules through tsc, not a second linter, run by the gate (`biome ci`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.types",
      "concern": "stack/node",
      "statement": "node types: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "TypeScript `strict` with noUncheckedIndexedAccess, `tsc --noEmit` in the gate, run by the gate (`tsc`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.dependencies",
      "concern": "stack/node",
      "statement": "node dependencies: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "knip (unused and missing dependencies, unused exports); versions pinned by the lockfile, run by the gate (`knip`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.tests",
      "concern": "stack/node",
      "statement": "node tests: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "vitest, headless, run once (not in watch mode); the gate reaches a test runner",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.coverage",
      "concern": "stack/node",
      "statement": "node coverage: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "coverage thresholds in the vitest config, enforced by `vitest run --coverage`, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.spelling",
      "concern": "stack/node",
      "statement": "node spelling: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's own `gate lint` or `gate spell`, which run codespell (its `[tool.codespell]` config is the repo's), run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.architecture",
      "concern": "stack/node",
      "statement": "node architecture: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "dependency-cruiser: forbidden-edge rules between folders and workspace packages, no circular dependencies, one .dependency-cruiser.cjs, run by the gate (`depcruise`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.hooks",
      "concern": "stack/node",
      "statement": "node hooks: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "prek runs biome and typos on staged files (pre-commit); just check on pre-push",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.node.dep-audit",
      "concern": "stack/node",
      "statement": "node dep-audit: the profile's tool is set up and run by `just check`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's `dep-audit` step: `pnpm audit --json` over the lockfile (no install); an advisory at or above the floor (`level` in `.config/dep-audit/node.toml`, default moderate) fails unless that file allows it with a reason and an `until` date, and an entry no longer needed fails too; offline it says so and passes without recording the tree as green, run by the gate (`blueprint.node_audit`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "frontend"
    },
    {
      "id": "stack.edges",
      "concern": "stack",
      "statement": "stacks sharing the repo touch only through a declared [[edge]] with a contract file",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "node -> python-uv via contract/schema.json",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "framework.mcp.profile",
      "concern": "framework/mcp",
      "statement": "the shelf has a profile for mcp: the tool for every role",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "provisional profile, in backend: framework-version: fastmcp (standalone, PrefectHQ) in [project].dependencies with a lower bound and a major cap, resolved in uv.lock; the negotiated protocol version is asserted in one test so an SDK bump that moves it shows as a diff · project-hygiene: stdout belongs to the protocol: no print() in server code (ruff T20 on, per-file ignore only for tests and the CLI module), logging goes to stderr; a stdio subprocess test proves the stream holds only JSON-RPC · build: a stdio smoke test starts the real entrypoint (`python -m <pkg>` or the console script) as a subprocess with fastmcp's StdioTransport, completes the handshake, lists tools, makes one call and one bad call; it runs inside `just check` as an ordinary pytest test · tests: in-memory contract tests: `Client(server)` against the built FastMCP object, no subprocess, no network; Gherkin through the shelf's mcp-steps where the steps are shared; a bad-argument call returns an is_error result an agent can act on · surface-integrity: every tool is declared with the shelf's `verbs` (`@verbs.read(open_world=...)` or `@verbs.write(destructive=..., idempotent=..., open_world=...)` on an `App`; the four hints are required, and the build check refuses a tool missing one), and one test runs `verbs.lint` so a raw `.tool(`, `add_tool(` or `FunctionTool.from_function(` fails `just check`; the tool list is a committed snapshot: wire JSON of list_tools (names, descriptions, inputSchema, outputSchema, annotations), sorted, diffed by a test; plus property tests over the live list: every tool has a description, annotations that are set (not the pessimistic defaults; with `verbs` the build check refuses a tool missing any of the four), and inputSchema.additionalProperties false · architecture: the domain core does not import fastmcp; the server module is a thin adapter (register tools, map errors, set annotations) that calls core functions; auth and transport options are read from one config object, not from tool bodies; provisional: written, not yet proven in a second repo",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.framework-version",
      "concern": "framework/mcp",
      "statement": "mcp framework-version: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "fastmcp (standalone, PrefectHQ) in [project].dependencies with a lower bound and a major cap, resolved in uv.lock; the negotiated protocol version is asserted in one test so an SDK bump that moves it shows as a diff",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.project-hygiene",
      "concern": "framework/mcp",
      "statement": "mcp project-hygiene: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "stdout belongs to the protocol: no print() in server code (ruff T20 on, per-file ignore only for tests and the CLI module), logging goes to stderr; a stdio subprocess test proves the stream holds only JSON-RPC",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.binary-assets",
      "concern": "framework/mcp",
      "statement": "mcp binary-assets: the profile's tool is set up and run",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "an MCP server ships no binary assets; resources it serves are produced by code and covered by the contract tests",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.build",
      "concern": "framework/mcp",
      "statement": "mcp build: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered test step, `blueprint gate test`, which runs pytest, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.tests",
      "concern": "framework/mcp",
      "statement": "mcp tests: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered test step, `blueprint gate test`, which runs pytest, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.surface-integrity",
      "concern": "framework/mcp",
      "statement": "mcp surface-integrity: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "blueprint's rendered test step, `blueprint gate test`, which runs pytest, run by the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.architecture",
      "concern": "framework/mcp",
      "statement": "mcp architecture: the profile's tool is set up and run",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the domain core does not import fastmcp; the server module is a thin adapter (register tools, map errors, set annotations) that calls core functions; auth and transport options are read from one config object, not from tool bodies, run by the gate (`lint-imports`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "framework.mcp.hooks",
      "concern": "framework/mcp",
      "statement": "mcp hooks: the profile's tool is set up and run",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no MCP-specific hook: the snapshot and contract tests are in the gate, and a hook that built the server per commit would repeat the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "framework"
    },
    {
      "id": "hooks.no-tests-at-commit",
      "concern": "hooks",
      "statement": "no hook that runs at commit time runs the test suite or the gate: tests belong to the pre-push gate",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no commit-time hook runs tests or the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.pre-push-is-the-gate",
      "concern": "hooks",
      "statement": "pre-push hooks are only the gate, bd's own and git lfs push: no second, partial gate",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pre-push runs the gate and bd's events only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.fail-closed",
      "concern": "hooks",
      "statement": "no hook swallows its own failure (`|| true`, a trailing `exit 0`)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no hook ends in an unconditional exit 0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.no-clone-path",
      "concern": "hooks",
      "statement": "no hook is resolved through a shelf clone (SHELF_HOME, ../shelf, ~/Workspaces/shelf): the tool is a pinned dependency",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no hook path goes through a shelf clone",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.gate-always-runs",
      "concern": "hooks",
      "statement": "the pre-push gate hook sets always_run and has no files filter, so a push cannot skip it by touching other files",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the gate hook always runs",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.parses",
      "concern": "hooks",
      "statement": "no hook `entry:` is an unquoted YAML value that YAML cannot read (a `: ` or ` #` inside it)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every entry, name and args value is readable YAML",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.one-command",
      "concern": "gate",
      "statement": "`just check` exists and every recipe it names resolves",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`just --dry-run check` resolves",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.runner",
      "concern": "gate",
      "statement": "the gate runner is just: a justfile holds the gate, not a Makefile",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "a justfile holds the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.no-ci",
      "concern": "gate",
      "statement": "the repo holds no GitHub Actions configuration (no repository has CI, ADR 0027)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 GitHub Actions file(s), each excused by an [[override]] id = \"gate.no-ci\" with a reason",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.no-audit-leftovers",
      "concern": "gate",
      "statement": "docs/blueprint holds no tracked audit baseline (checkpoints.txt) or narrative report: the audit writes nothing tracked (ADR 0018)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "docs/blueprint holds no tracked baseline or audit report",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.step-inputs",
      "concern": "gate",
      "statement": "every `check` step has inputs: the blueprint default or the repo exception in gate-inputs.toml, so an unaffected commit does no work",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "23 steps have inputs (the blueprint's defaults plus this repo's exceptions)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.narrowed-inputs-have-a-reason",
      "concern": "gate",
      "statement": "a step whose default inputs gate-inputs.toml narrows says why in [narrow]",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no step narrows its default inputs",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.wide-inputs-have-a-reason",
      "concern": "gate",
      "statement": "every gate step declared `*` (runs on any change) says why in gate-inputs.toml's [wide]",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no step runs on any change",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.hooks-recipe",
      "concern": "gate",
      "statement": "prek owns the git hooks through .pre-commit-config.yaml and pre-push runs the gate",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".config/pre-commit-config.yaml owns the hooks and pre-push runs the gate",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.runs-blueprint",
      "concern": "gate",
      "statement": "`just check` runs blueprint's per-commit checkpoints (`just blueprint`)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`just check` reaches the blueprint checkpoints (`blueprint check --brief`, or `blueprint gate blueprint`)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.guards-have-red-tests",
      "concern": "gate",
      "statement": "every repo-local script `just check` runs has a test that names it",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "`just check` runs no repo-local script",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.checkers-wired",
      "concern": "gate",
      "statement": "every check/lint script under tools/ or scripts/ is run by `just check`",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no check_*/lint_* script under tools/ or scripts/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.superseded-scripts",
      "concern": "gate",
      "statement": "no gate script the shelf now ships as a package is copied into tools/ or scripts/",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "none of affected.py, changed.py, gate_state.py, preset_drift.py under tools/ or scripts/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.lfs-binaries",
      "concern": "gate",
      "statement": "in a repo that uses LFS, every binary blob in git is an LFS pointer",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "the repo declares no LFS pattern (.gitattributes has no filter=lfs)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.recipe-calls",
      "concern": "gate",
      "statement": "every recipe's call of blueprint uses flags that exist and runs the pinned engine, never a shelf clone",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every recipe's blueprint call uses flags that exist, from the pinned engine",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.recipe-shadowing",
      "concern": "gate",
      "statement": "the justfile redefines no recipe blueprint renders unless an [[override]] declares why (a shadowed step is unchecked)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the justfile redefines none of blueprint's 48 recipes",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.lint-paths-cover-python",
      "concern": "gate",
      "statement": "`lint-paths` in [tool.blueprint.gate], when set, covers every tracked .py file",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "861 tracked .py files, all under lint-paths (., ../.a2kay/jobs, ../tools)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-minimum-version",
      "concern": "gate",
      "statement": "the just text declares `set minimum-version`, so an older just says which version it needs",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the justfile declares minimum-version 1.58.0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-quoting",
      "concern": "gate",
      "statement": "no recipe parameter stands outside quotes in a shell body (it splits on spaces)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every parameter of the 57 recipes is quoted in its body",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-comment-paths",
      "concern": "gate",
      "statement": "a backticked path in a justfile comment exists (from the repo root or the comment's module folder)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every path named in a justfile comment exists (8 checked)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-fmt",
      "concern": "gate",
      "statement": "every justfile (the root one, the rendered parts, each module) is what `just --fmt` writes",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`just --fmt --check` passes on 11 justfile(s)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-script",
      "concern": "gate",
      "statement": "a bash recipe is `[script]` under one strict `set script-interpreter`, not a shebang header written by hand",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no shell shebang recipe, and every `[script('bash')]` has the interpreter setting",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-arg",
      "concern": "gate",
      "statement": "a recipe parameter its body compares against fixed words carries an `[arg(pattern=...)]` (a bad value fails at parse)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "every parameter a body compares against fixed words has an `[arg]` pattern",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.just-shellcheck",
      "concern": "gate",
      "statement": "every shebang-bash or `[script]` recipe body passes shellcheck (interpolations replaced by a word)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "12 recipe bodies pass shellcheck",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.module-declared",
      "concern": "gate",
      "statement": "every code folder below the root is a declared [[module]] named by its folder, with its folder and its own mod.just",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "2 declared module(s), each with its folder and mod.just: frontend, backend",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "gate.module-snippets",
      "concern": "gate",
      "statement": "the plugin snippets composed into a module do not collide with each other or with its mod.just, and fit its stacks",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no declared module or no plugin snippet",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.tracker",
      "concern": "backlog",
      "statement": "the repo tracks its work in beads",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "beads initialised (.beads/config.yaml)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.lock-ignored",
      "concern": "backlog",
      "statement": "bd's lock file beside .beads/ (.beads.gate.lock) is git-ignored",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".beads.gate.lock is git-ignored",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-tracked-export",
      "concern": "backlog",
      "statement": "no beads JSONL export is tracked by git (the Dolt history is the record)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no JSONL under .beads is tracked",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-export-file",
      "concern": "backlog",
      "statement": "no .beads/issues.jsonl on disk: it is a passive export, not a sync path",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no .beads/issues.jsonl",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-duplicate-remote",
      "concern": "backlog",
      "statement": "`sync.remote` does not repeat git origin (bd derives the Dolt remote from origin; a copy drifts, e.g. ssh against https)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no sync.remote: bd uses git origin",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.hooks-recipe",
      "concern": "backlog",
      "statement": "bd's five events run from the prek config (`bd hooks run <event>`), the config installs every stage, and no bd hook files are tracked",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".config/pre-commit-config.yaml runs bd's five events",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.worktree-database",
      "concern": "backlog",
      "statement": "a linked git worktree holds no bd database of its own: every worktree shares the main checkout's",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "not a linked worktree",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-local-override",
      "concern": "backlog",
      "statement": "nothing outside .beads/config.yaml weakens bd: no config.local.yaml, no BD_* in the session env",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no local file or session env overrides bd",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.no-tracker-file",
      "concern": "backlog",
      "statement": "no second backlog: no TODO.md or docs/backlog.md beside beads",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "beads is the only backlog",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "backlog.hooks-spare-beads",
      "concern": "backlog",
      "statement": "an end-of-file-fixer hook excludes .beads/, which bd writes",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no end-of-file-fixer reaches .beads/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "hooks.beads-sync",
      "concern": "hooks",
      "statement": "a beads repo syncs through `bd sync`: at pre-push (fatal) and on post-merge and post-checkout (pull)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "`bd sync` runs at pre-push, post-merge and post-checkout",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "agents.bd-metrics-off",
      "concern": "agents",
      "statement": "every agent session runs bd with metrics off (BD_DISABLE_METRICS=1 in .claude/settings.json)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "BD_DISABLE_METRICS=1 in .claude/settings.json",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "agents.session-hooks",
      "concern": "agents",
      "statement": "Claude Code session hooks: SessionStart primes the backlog, Stop flags open work",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "SessionStart runs bd prime; Stop flags in-progress beads",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "secrets.scanner",
      "concern": "secrets",
      "statement": "gitleaks is pinned in mise.toml and the hooks or the gate run it over the changed code, not the whole history",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "gitleaks pinned; run from .config/pre-commit-config.yaml, the gate's `secrets` step",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "workflows.lint",
      "concern": "workflows",
      "statement": "a repo with GitHub workflows pins actionlint in mise.toml and its gate runs it and the pinned-SHA check on `uses:`",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 workflow(s); actionlint pinned and run, every `uses:` checked for a SHA",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "layout.stacks-in-own-folders",
      "concern": "layout",
      "statement": "with two code bases the root holds repo-level files only: each lives in backend/ or frontend/ (ADR 0034)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "python-uv in backend/; node in frontend/",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.root-files-in-config",
      "concern": "layout",
      "statement": "tool config files sit in .config/ and caches in .cache/, not at the repo root (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "tool config is in .config/ and caches are in .cache/ (nothing at the root could move)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.one-config-per-tool",
      "concern": "layout",
      "statement": "a tool's config is defined once per repo: a project that differs extends the shared base and carries only the delta (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "each tool's config is defined once, or extends a shared base",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.blueprint-parts-in-config",
      "concern": "layout",
      "statement": "the blueprint's rendered parts and the justfile imports of them are in .config/blueprint/, not .blueprint/ (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "the rendered parts are in .config/blueprint/ (or the repo renders none)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.no-stale-twin",
      "concern": "layout",
      "statement": "no file sits at an old place while the same file exists at its new place (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no file is left behind at an old place",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "layout.blueprint-toml-in-config",
      "concern": "layout",
      "statement": "the repo's blueprint.toml sits in .config/, not at the repo root (ADR 0035)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no blueprint.toml at the root",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.python-pin",
      "concern": "stack/python-uv",
      "statement": ".python-version pins one X.Y, inside every requires-python range",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": ".python-version 3.12",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.python-range",
      "concern": "stack/python-uv",
      "statement": "requires-python is \">=X.Y\" everywhere, with no upper cap",
      "verdict": "passing",
      "set_up": true,
      "working": false,
      "evidence": "override not-supported until 2027-01-29, decided by owner: onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve (saw: upper bound on requires-python: . (>=3.12,<3.15))",
      "remediation": "drop the cap: \">=X.Y\" only; a cap blocks installs on new Pythons",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.uv-version",
      "concern": "stack/python-uv",
      "statement": "uv's version floor is declared ([tool.uv] required-version)",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "pyproject.toml: required-version >=0.13.0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.uv-images",
      "concern": "stack/python-uv",
      "statement": "container images install the pinned uv, not the newest",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no image copies uv",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack",
      "project": "backend"
    },
    {
      "id": "stack.python-uv.pyrefly-errors",
      "concern": "stack",
      "statement": "the type checker raises the error kinds that replace a test to `error`: a forgotten await, an Any returned, an unused suppression",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "all 6 kinds are errors: unused-coroutine, explicit-any, no-any-return-explicit, no-any-return-implicit, unused-ignore, unused-type-ignore",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.ruff-rules-kept",
      "concern": "stack",
      "statement": "the ruff rules that replace a test of a known Python trap stay selected: B023, B006, RUF012, PLW0603, PLW2901, A001, F811, ASYNC",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "all 8 are selected: B023, B006, RUF012, PLW0603, PLW2901, A001, F811, ASYNC",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.pure-core-imports",
      "concern": "stack",
      "statement": "a declared pure core imports no ambient module (clock, environment, sockets, randomness): an import-linter forbidden contract says so",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no pure core declared, so nothing to forbid (`[tool.blueprint.verify] pure-core = [...]` declares one)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.python-uv.platform-typecheck",
      "concern": "stack",
      "statement": "a repo that claims more than one OS type-checks each: mypy --platform <os>, because pyrefly does not apply typeshed's platform gating",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "no multi-OS claim (`[tool.blueprint.verify] platforms = [\"win32\", \"linux\"]` makes one)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "tools.pnpm-only",
      "concern": "tools",
      "statement": "a node stack uses pnpm only: no npm or yarn lockfile, packageManager, or recipe",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no npm, yarn file, table, dependency or recipe line; pnpm only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "tools.uv-only",
      "concern": "tools",
      "statement": "a Python stack uses uv only: no pip, poetry or pipenv file, table, or recipe",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no pip, poetry, pipenv file, table, dependency or recipe line; uv only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "tools.pyrefly-only",
      "concern": "tools",
      "statement": "a Python stack type-checks with pyrefly only: no mypy or ty file, table, dependency, or recipe",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no mypy, ty file, table, dependency or recipe line; pyrefly only",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "generic"
    },
    {
      "id": "stack.tool-pins",
      "concern": "stack",
      "statement": "every tool the repo runs is pinned exactly in mise.toml and locked in mise.lock",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "16 tools pinned and locked: actionlint 1.7.12, ast-grep 0.51.3, bd 1.3.1, dclint 3.1.0, docker-compose 5.6.0, dockerfmt 0.5.4, gitleaks 8.30.1, hadolint 2.15.1, just 1.58.0, node 24.21.0, pnpm 10.32.1, prek 0.5.5, rg 16.0.0, shellcheck 0.11.0, uv 0.13.0, yamlfmt 0.21.0",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.agent-cli-pins",
      "concern": "stack",
      "statement": "mise.toml pins no agent CLI (codex, claude code, opencode, gemini): they update themselves on each machine",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "no self-updating agent CLI is pinned",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.mise-no-ranges",
      "concern": "stack",
      "statement": "no mise config in the repo, under any file name, holds `latest` or a version range: mise looks it up over the network",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "1 mise config file(s), every tool pinned exactly",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.one-owner",
      "concern": "stack",
      "statement": "every pinned fact (Python, .NET SDK, uv) is held by its one owner file, never copied",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "3 facts, each in its one owner file",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "stack.shelf-sources",
      "concern": "stack",
      "statement": "every shelf git source in [tool.uv.sources] shares one tag and one URL spelling, and override-dependencies re-pins no shelf package",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "49 shelf sources at one tag and one spelling",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "stack"
    },
    {
      "id": "agents.instructions",
      "concern": "agents",
      "statement": "AGENTS.md is the single source of instructions; CLAUDE.md may only import it with @AGENTS.md",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "AGENTS.md is the only instructions file (no CLAUDE.md, .claude/CLAUDE.md or shared CLAUDE.local.md)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "agents.worktrees",
      "concern": "agents",
      "statement": "every agent works in its own git worktree; the worktree folders are git-ignored",
      "verdict": "passing",
      "set_up": true,
      "working": true,
      "evidence": "ignored: .claude/worktrees/, .worktrees/; the rule is in docs/agents/working-with-agents.md",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    },
    {
      "id": "agents.worktrees-in-sync",
      "concern": "agents",
      "statement": "the worktree this agent works in merges into main and takes main's changes within a day",
      "verdict": "not applicable",
      "set_up": null,
      "working": null,
      "evidence": "this is not a linked worktree (other sessions' worktrees: agents.other-worktrees, in the audit)",
      "remediation": "",
      "fixed_by": "agent",
      "blueprint_gap": false,
      "layer": "agent"
    }
  ]
}

```

### 07-upgrade.stderr

```text
(empty)

```

### 08-diff-stat.txt

```text
 backend/pyproject.toml |  98 ++++++++++++------------
 backend/uv.lock        | 203 +++++++++++++++++++++++++------------------------
 2 files changed, 151 insertions(+), 150 deletions(-)

```
