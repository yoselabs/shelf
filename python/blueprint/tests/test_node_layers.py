from __future__ import annotations

import json
import multiprocessing
import shutil
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import TYPE_CHECKING

import pytest
from blueprint.stacks.node.design_rules import design_ast, node_design
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from collections.abc import Mapping


def _write_sources(repo: Path, sources: dict[str, str], manifests: Mapping[str, Mapping[str, object]]) -> None:
    for name, content in sources.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    for name, manifest in manifests.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(manifest))


def _scan(
    repo: Path, sources: dict[str, str], manifests: Mapping[str, Mapping[str, object]] | None = None
) -> dict[tuple[str, str], tuple[str, ...]]:
    _write_sources(repo, sources, manifests or {"package.json": {"dependencies": {"fastify": "*"}}})
    return node_design.scan(repo, list(sources), list(sources))


@pytest.mark.parametrize(
    ("source", "target", "statement", "rule"),
    [
        ("a/service.ts", None, 'import type { Request } from "fastify";', "node-service-framework"),
        ("a/order.service.ts", None, 'import express from "express";', "node-service-framework"),
        ("a/routes.ts", "a/repository.ts", 'import { db } from "./repository.js";', "node-feature-layers"),
        ("a/repository.ts", "a/service.ts", 'import type { Service } from "./service";', "node-feature-layers"),
        ("a/repository.ts", "a/routes.ts", 'export { route } from "./routes";', "node-feature-layers"),
        ("a/service.ts", "b/routes.ts", 'import { route } from "../b/routes.js";', "node-feature-layers"),
        ("a/service.ts", "b/repository.ts", 'import { db } from "../b/repository";', "node-feature-layers"),
        ("a/service.ts", "main.ts", 'import { app } from "../main.js";', "node-feature-layers"),
        ("a/service.ts", "index.ts", 'import { app } from "..";', "node-feature-layers"),
    ],
)
def test_feature_boundaries_report_the_import_and_accepted_replacement(
    tmp_path: Path, source: str, target: str | None, statement: str, rule: str
) -> None:
    sources = {f"src/{source}": statement}
    if target is not None:
        sources[f"src/{target}"] = "export {};"
    found = _scan(tmp_path, sources)
    assert (rule, f"src/{source}") in found
    assert "instead" in found[rule, f"src/{source}"][0]
    sources[f"src/{source}"] = "export {};"
    assert _scan(tmp_path, sources) == {}


@pytest.mark.parametrize("extension", ["ts", "tsx", "js", "mts"])
def test_feature_cycles_follow_indexes_but_ignore_type_edges(tmp_path: Path, extension: str) -> None:
    a = f"src/new_feature/entry.{extension}"
    b = f"src/another/index.{extension}"
    sources = {a: 'import { second } from "../another";', b: 'import { first } from "../new_feature/entry";'}
    found = _scan(tmp_path, sources)
    assert ("node-feature-cycle", a) in found
    assert ("node-feature-cycle", b) in found
    sources[b] = 'import type { A } from "../new_feature/entry";'
    assert _scan(tmp_path, sources) == {}


@pytest.mark.parametrize("framework", ["fastify", "express", "hono", "koa"])
def test_composition_root_service_calls_and_tests_are_accepted(tmp_path: Path, framework: str) -> None:
    sources = {
        "src/main.ts": 'import { route } from "./a/routes"; import { db } from "./b/repository";',
        "src/service.ts": f'import framework from "{framework}";',
        "src/a/routes.ts": 'import { run } from "./service";',
        "src/a/service.ts": 'import { db } from "./repository"; import type { B } from "../b/service";',
        "src/a/repository.ts": "export const db = {};",
        "src/b/service.ts": "export type B = string;",
        "src/b/repository.ts": "export const db = {};",
        "src/a/service.test.ts": f'import x from "{framework}"; import pg from "pg"; db.selectFrom("x");',
    }
    assert _scan(tmp_path, sources, {"package.json": {"dependencies": {framework: "*"}}}) == {}


@pytest.mark.parametrize(
    "library",
    ["pg", "kysely", "postgres", "drizzle-orm/pg-core", "@prisma/client", "mysql2/promise", "better-sqlite3", "node:sqlite", "mongodb"],
)
def test_database_value_imports_belong_in_repositories(tmp_path: Path, library: str) -> None:
    path = "src/feature/service.ts"
    assert ("node-repository-import", path) in _scan(tmp_path, {path: f'import db from "{library}";'})
    assert _scan(tmp_path, {path: f'import type {{ Db }} from "{library}";'}) == {}


@pytest.mark.parametrize(
    "query",
    [
        'db.selectFrom("x")',
        'db.insertInto("x")',
        'db.updateTable("x")',
        'db.deleteFrom("x")',
        'db.replaceInto("x")',
        'db.mergeInto("x")',
        "sql`select 1`",
        "sql`select * from customers where id = ${customerId}`",
        "prisma.$queryRaw`select 1`",
        "prisma.$queryRaw`select * from customers where id = ${customerId}`",
        "prisma.$executeRaw`delete from customers where id = ${customerId}`",
        'prisma.$executeRaw("delete from x")',
    ],
)
def test_queries_belong_in_repositories(tmp_path: Path, query: str) -> None:
    path = "src/feature/service.ts"
    assert ("node-repository-query", path) in _scan(tmp_path, {path: f"{query};"})
    assert _scan(tmp_path, {"src/feature/repository.ts": f"{query};"}) == {}


@pytest.mark.parametrize("extension", ["ts", "tsx", "js", "mts"])
@pytest.mark.parametrize(
    "source",
    [
        'import pg from "pg"; const db = new pg.Pool(); db.query(statement);',
        'import * as pg from "pg"; const db = new pg.Client(); db.query("select 1", []);',
        'import { Pool as Connection } from "pg"; const db = new Connection(); db.query(statement);',
        'import postgres from "postgres"; const db = postgres(); db.query(statement);',
        'import mysql from "mysql2/promise"; const db = await mysql.createConnection({}); db.query(statement);',
        'import { createPool as connect } from "mysql2"; const db = connect({}); db.query(statement);',
        'import pg from "pg"; new pg.Pool().query(statement);',
        'import { db as connection } from "../db.js"; connection.query(statement);',
        'import { db } from "../db.js"; const connection = db; connection.query(statement);',
        'import * as database from "../db.js"; database.connection.query(statement);',
    ],
)
def test_database_query_receivers_follow_imports_and_creation(tmp_path: Path, extension: str, source: str) -> None:
    path = f"src/feature/service.{extension}"
    sources = {path: source, "src/db.ts": "export const db = {};"}
    found = _scan(tmp_path, sources)
    assert len(found["node-repository-query", path]) == 1
    assert ("node-repository-query", path) in node_design.scan(tmp_path, [path], list(sources))


@pytest.mark.parametrize(
    "source",
    [
        'import type { Pool as Db } from "pg"; function run(db: Db) { db.query(statement); }',
        'import { type PoolClient } from "pg"; const run = (db: PoolClient) => db.query(statement);',
        'import type * as pg from "pg"; function run(db: pg.Client) { db.query(statement); }',
        'import type { Connection } from "mysql2/promise"; function run(db: Connection) { db.query(statement); }',
        'import type { Db } from "../database/connect.js"; function run(db: Db) { db.query(statement); }',
        'import type { Pool } from "pg"; class Service { constructor(private db: Pool) {} run() { this.db.query(statement); } }',
        'import type { Pool } from "pg"; class Service { private db: Pool; run() { this.db.query(statement); } }',
        'import pg from "pg"; class Service { db = new pg.Pool(); run() { this.db.query(statement); } }',
    ],
)
def test_database_types_identify_parameters_and_fields(tmp_path: Path, source: str) -> None:
    path = "src/feature/service.ts"
    found = _scan(tmp_path, {path: source, "src/database/connect.ts": "export type Db = object;"})
    assert len(found["node-repository-query", path]) == 1


@pytest.mark.parametrize("extension", ["ts", "tsx"])
@pytest.mark.parametrize(
    "source",
    [
        'db.query("select 1");',
        "const db = unknownFactory(); db.query(statement);",
        'import { QueryClient } from "@tanstack/react-query"; const db = new QueryClient(); db.query(statement);',
        'import { ApolloClient } from "@apollo/client"; const db = new ApolloClient({}); db.query(statement);',
        'import { GraphQLClient } from "graphql-request"; const db = new GraphQLClient(url); db.query(statement);',
        'import http from "./http"; http.query(statement);',
        'import type { Client } from "./http"; function run(db: Client) { db.query(statement); }',
        'import pg from "pg"; const db = new HttpClient(); db.query(statement);',
        'import { types } from "pg"; types.query(statement);',
        'import type { QueryResult } from "pg"; function run(db: QueryResult) { db.query(statement); }',
        'import { db } from "../db.js"; function run(db) { db.query(statement); }',
        'import { db } from "../db.js"; const run = db => db.query(statement);',
        'import { db } from "../db.js"; function run({ db }) { db.query(statement); }',
        'import { db } from "../db.js"; function run() { const db = http; db.query(statement); }',
        'import { db } from "../db.js"; db = http; db.query(statement);',
        'import pg from "pg"; function run(pg) { const db = new pg.Pool(); db.query(statement); }',
        'import type { Pool } from "pg"; function first(db: Pool) {} function second(db) { db.query(statement); }',
        'import type { Pool } from "pg"; class First { db: Pool; } class Second { run() { this.db.query(statement); } }',
        'import { db } from "../../other/src/db.js"; db.query(statement);',
        'import { db } from "../db.js"; wrapper.db.query(statement);',
        'import { http } from "../platform/http.js"; http.query(statement);',
        'import { http } from "./repository.js"; http.query(statement);',
        'import { db } from "../db.js"; try {} catch (db) { db.query(statement); }',
        'import { db } from "../db.js"; for (const db of clients) { db.query(statement); }',
        'import { Pool } from "pg"; function run() { class Pool {} const db = new Pool(); db.query(statement); }',
        'import type { Pool } from "pg"; function run<Pool>(db: Pool) { db.query(statement); }',
        ('import type { Pool } from "pg"; class Outer { db: Pool; run() { return class Inner { run() { this.db.query(statement); } }; } }'),
        'import type { Pool } from "pg"; class Outer { db: Pool; run() { return { run() { this.db.query(statement); } }; } }',
    ],
)
def test_non_database_and_unknown_query_receivers_are_accepted(tmp_path: Path, extension: str, source: str) -> None:
    path = f"src/feature/service.{extension}"
    sources = {
        path: source,
        "src/db.ts": "export const db = {};",
        "src/http.ts": "export {};",
        "src/platform/http.ts": "export {};",
        "src/feature/repository.ts": "export {};",
        "other/src/db.ts": "export {};",
    }
    manifests = {"package.json": {"dependencies": {"fastify": "*"}}, "other/package.json": {"name": "other"}}
    assert ("node-repository-query", path) not in _scan(tmp_path, sources, manifests)


@pytest.mark.parametrize(
    "path",
    [
        "src/a/repository.ts",
        "src/a/order.repository.ts",
        "src/db.ts",
        "src/a/database.ts",
        "src/schema.ts",
        "src/db/connect.ts",
        "src/database/connect.ts",
        "src/migrations/one.ts",
        "src/platform/db.ts",
        "tests/service.ts",
        "e2e/service.ts",
        "src/a/service.spec.ts",
    ],
)
def test_database_plumbing_and_tests_are_exempt(tmp_path: Path, path: str) -> None:
    assert _scan(tmp_path, {path: 'import pg from "pg"; const db = new pg.Pool(); db.query("select 1");'}) == {}


def test_browser_tests_do_not_contribute_feature_findings_or_cycles(tmp_path: Path) -> None:
    sources = {
        "src/e2e/service.ts": 'import fastify from "fastify"; import { run } from "../a/service";',
        "src/a/service.ts": 'import { browser } from "../e2e/service";',
        "e2e/routes.ts": 'import { db } from "../src/a/repository";',
        "src/a/repository.ts": "export {};",
    }
    assert _scan(tmp_path, sources) == {}


def test_transactions_and_non_syntax_are_accepted_without_a_repository(tmp_path: Path) -> None:
    assert _scan(tmp_path, {"src/a/service.ts": 'db.transaction(async tx => save(tx)); const text = "db.query(sql)";'}) == {}
    assert (
        _scan(tmp_path, {"src/a/service.ts": 'import pg from "pg"; db.query(sql);'}, {"package.json": {"dependencies": {"react": "*"}}})
        == {}
    )


def _parts() -> dict[str, dict[str, object]]:
    return {
        "backend/package.json": {"name": "@app/backend", "exports": {"./contract": {"types": "./src/contract/index.ts"}}},
        "frontend/package.json": {"name": "@app/frontend"},
    }


@pytest.mark.parametrize(
    "statement",
    [
        'import { Reply } from "@app/backend/contract";',
        'import {} from "@app/backend/contract";',
        'import { type as Reply } from "@app/backend/contract";',
        'import type { Internal } from "@app/backend/internal";',
        'import type { Internal } from "@app/backend";',
        'import type { Reply } from "../../backend/src/contract/index.js";',
        'export type { Internal } from "@app/backend/internal";',
        'const b = require("@app/backend/contract");',
        'const b = import("@app/backend/contract");',
    ],
)
def test_parts_are_used_only_through_type_contract_imports(tmp_path: Path, statement: str) -> None:
    path = "frontend/src/main.ts"
    sources = {path: statement, "backend/src/contract/index.ts": "export type Reply = string;"}
    assert ("node-part-contract", path) in _scan(tmp_path, sources, _parts())
    sources[path] = 'import type { Reply } from "@app/backend/contract";'
    assert _scan(tmp_path, sources, _parts()) == {}


def test_a_library_part_is_imported_like_any_dependency(tmp_path: Path) -> None:
    path = "tool/src/main.ts"
    sources = {path: 'import { money } from "@app/cost";', "cost/src/index.ts": "export const money = 1;"}
    manifests: dict[str, dict[str, object]] = {"tool/package.json": {"name": "@app/tool"}, "cost/package.json": {"name": "@app/cost"}}
    assert _scan(tmp_path, sources, manifests) == {}
    manifests["cost/package.json"]["dependencies"] = {"hono": "*"}
    assert ("node-part-contract", path) in _scan(tmp_path, sources, manifests)


@pytest.mark.parametrize("statement", ['import pg from "pg";', 'import type { App } from "../service.js";'])
def test_contract_graph_contains_only_zod_and_contract_files(tmp_path: Path, statement: str) -> None:
    sources = {
        "backend/src/contract/index.ts": 'export { Reply } from "./reply.js";',
        "backend/src/contract/reply.ts": statement,
        "backend/src/service.ts": "export type App = string;",
        "frontend/src/main.ts": 'import type { Reply } from "@app/backend/contract";',
    }
    assert ("node-contract-imports", "backend/src/contract/reply.ts") in _scan(tmp_path, sources, _parts())
    sources["backend/src/contract/reply.ts"] = 'import { z } from "zod"; export const Reply = z.string();'
    assert _scan(tmp_path, sources, _parts()) == {}


@pytest.mark.parametrize(
    "statement",
    [
        'import type { Db } from "./repository.js";',
        'import { type Db } from "./repository.js";',
        'export type { Db } from "./repository.js";',
        'const db = require("./repository.js");',
        'const db = import("./repository.js");',
    ],
)
def test_routes_cannot_bypass_repository_boundary_with_other_import_forms(tmp_path: Path, statement: str) -> None:
    path = "src/a/routes.ts"
    sources = {path: statement, "src/a/repository.ts": "export type Db = string;"}
    assert ("node-feature-layers", path) in _scan(tmp_path, sources)


@pytest.mark.parametrize("statement", ['import { type A } from "../a/service";', 'export type { A } from "../a/service";'])
def test_inline_types_and_type_reexports_do_not_create_cycles(tmp_path: Path, statement: str) -> None:
    sources = {"src/a/service.ts": 'import { B } from "../b/service";', "src/b/service.ts": statement}
    assert _scan(tmp_path, sources) == {}


def test_new_folders_nested_parts_and_changed_file_selection(tmp_path: Path) -> None:
    manifests = {"apps/api/package.json": {"dependencies": {"koa": "*"}}}
    a = "apps/api/src/arbitrary/nested/thing.ts"
    b = "apps/api/src/recent/nested/other.ts"
    sources = {a: 'import { second } from "../../recent/nested/other.js";', b: 'import { first } from "../../arbitrary/nested/thing.js";'}
    _scan(tmp_path, sources, manifests)
    found = node_design.scan(tmp_path, [a], list(sources))
    assert set(found) == {("node-feature-cycle", a)}


def test_contract_export_must_exist_and_inline_type_import_is_accepted(tmp_path: Path) -> None:
    sources = {
        "frontend/src/main.ts": 'import type { Reply } from "@app/backend/contract";',
        "backend/src/contract.ts": "export type Reply = string;",
    }
    manifests = _parts()
    manifests["backend/package.json"] = {"name": "@app/backend", "dependencies": {"hono": "*"}}
    assert ("node-part-contract", "frontend/src/main.ts") in _scan(tmp_path, sources, manifests)
    manifests["backend/package.json"] = {"name": "@app/backend", "exports": {"./contract": "./src/contract.js"}}
    sources["frontend/src/main.ts"] = 'import { type Reply } from "@app/backend/contract";'
    assert _scan(tmp_path, sources, manifests) == {}


@settings(derandomize=True, max_examples=12, deadline=None)
@given(count=st.integers(min_value=0, max_value=8), break_cycle=st.booleans())
def test_scan_terminates_on_feature_and_contract_cycles(count: int, *, break_cycle: bool) -> None:
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder)
        sources = {
            f"backend/src/f{index}/service.ts": (
                f'import {"type " if break_cycle and index == 0 else ""}{{ Item }} from "../f{(index + 1) % count}/service";'
            )
            for index in range(count)
        }
        sources.update(
            {
                "backend/src/contract/index.ts": 'export { Reply } from "./reply";',
                "backend/src/contract/reply.ts": 'export type { Reply } from "./index";',
                "frontend/src/main.ts": 'import type { Reply } from "@app/backend/contract";',
            }
        )
        manifests = _parts()
        manifests["backend/package.json"]["dependencies"] = {"hono": "*"}
        _write_sources(repo, sources, manifests)

        def verify() -> None:
            found = node_design.scan(repo, list(sources), list(sources))
            expected = {
                ("node-feature-cycle", f"backend/src/f{index}/service.ts") for index in range(count) if count > 1 and not break_cycle
            }
            assert set(found) == expected

        worker = multiprocessing.get_context("fork").Process(target=verify)
        worker.start()
        try:
            worker.join(0.5)
            assert worker.exitcode == 0
        finally:
            if worker.is_alive():
                worker.terminate()
                worker.join()
            worker.close()


def test_scan_added_time_against_environment_only_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources = {f"src/feature{index}/service.ts": 'import type { Db } from "kysely"; export const run = () => 1;' for index in range(200)}
    _write_sources(tmp_path, sources, {"package.json": {"dependencies": {"hono": "*"}}})
    baseline = tmp_path / "baseline"
    (baseline / "rules").mkdir(parents=True)
    shutil.copyfile(design_ast.RULES / "rules/node-env-outside-settings.yml", baseline / "rules/env.yml")
    shutil.copyfile(design_ast.RULES / "sgconfig.yml", baseline / "sgconfig.yml")

    def elapsed() -> float:
        start = perf_counter()
        assert node_design.scan(tmp_path, list(sources), list(sources)) == {}
        return perf_counter() - start

    with monkeypatch.context() as original:
        original.setattr(design_ast, "RULES", baseline)
        original.setattr(node_design, "REGISTRY", ("blueprint.stacks.node.design_rules.node_env",))
        before = median(elapsed() for _ in range(3))
    after = median(elapsed() for _ in range(3))
    sys.stdout.write(f"\n200-file scan: baseline={before:.4f}s full={after:.4f}s added={after - before:.4f}s\n")


def test_contract_helpers_are_discovered_through_imports_without_a_folder_list(tmp_path: Path) -> None:
    sources = {
        "backend/src/contract.ts": 'export { Reply } from "./shapes.js";',
        "backend/src/shapes.ts": 'import { z } from "zod"; export const Reply = z.string();',
        "frontend/src/main.ts": 'import type { Reply } from "@app/backend/contract";',
    }
    manifests = _parts()
    manifests["backend/package.json"]["exports"] = {"./contract": "./src/contract.ts"}
    assert _scan(tmp_path, sources, manifests) == {}
    sources["backend/src/shapes.ts"] = 'import type { Pool } from "pg";'
    assert ("node-contract-imports", "backend/src/shapes.ts") in _scan(tmp_path, sources, manifests)
