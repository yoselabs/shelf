from __future__ import annotations

import json
from textwrap import dedent
from typing import TYPE_CHECKING

from blueprint.tools import floor_biome

if TYPE_CHECKING:
    from pathlib import Path


def files(repo: Path, changes: dict[str, str]) -> dict[str, str]:
    package = json.loads(changes.get("package.json", "{}"))
    generated = {
        "package.json": _node_package(str(package.get("name", repo.name))),
        **_node_configuration(),
        **_greeting_service(),
        ".gitignore": "node_modules/\n.cache/\n",
    }
    changes.update({path: text for path, text in generated.items() if path in changes or not (repo / path).exists()})
    return changes


def _node_package(name: str) -> str:
    return (
        json.dumps(
            {
                "name": name,
                "private": True,
                "type": "module",
                "engines": {"node": ">=24"},
                "packageManager": "pnpm@10.34.10",
                "scripts": {
                    "start": "node src/main.ts",
                    "lint": "biome ci .",
                    "typecheck": "tsc --noEmit",
                    "deps": "knip",
                    "arch": "depcruise src --config .dependency-cruiser.cjs",
                    "test": "vitest run --coverage",
                },
                "dependencies": {"fastify": "5.12.10", "fastify-type-provider-zod": "7.0.0", "zod": "4.6.7"},
                "devDependencies": {
                    "@biomejs/biome": floor_biome.VERSION,
                    "@types/node": "24.19.5",
                    "@vitest/coverage-v8": "5.1.2",
                    "dependency-cruiser": "18.9.1",
                    "knip": "6.59.0",
                    "typescript": "7.1.2",
                    "vitest": "5.1.2",
                },
            },
            indent=2,
        )
        + "\n"
    )


def _node_configuration() -> dict[str, str]:
    return {
        "biome.json": _starter_text("""
            {
              "extends": ["./.config/blueprint/biome.base.json"],
              "files": {
                "includes": ["src/**", "tests/**", "*.json", "*.cjs", "*.config.ts"]
              }
            }
        """),
        "tsconfig.json": _starter_text("""
            {
              "extends": "./.config/blueprint/tsconfig.base.json",
              "compilerOptions": {
                "target": "ESNext",
                "module": "NodeNext",
                "noEmit": true,
                "allowImportingTsExtensions": true,
                "erasableSyntaxOnly": true,
                "verbatimModuleSyntax": true
              },
              "include": ["src/**/*.ts", "tests/**/*.ts", "vitest.config.ts"]
            }
        """),
        "knip.json": _starter_text("""
            {
              "project": ["src/**/*.ts", "tests/**/*.ts"]
            }
        """),
        ".dependency-cruiser.cjs": _greeting_layers(),
        "vitest.config.ts": _starter_text("""
            import { defineConfig } from "vitest/config";

            export default defineConfig({
              test: {
                coverage: {
                  provider: "v8",
                  include: ["src/**/*.ts"],
                  reportsDirectory: ".cache/coverage",
                  thresholds: { lines: 90, functions: 100, branches: 50, statements: 90 },
                },
              },
            });
        """),
    }


def _greeting_layers() -> str:
    return _starter_text("""
            module.exports = {
              forbidden: [
                { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
                { name: "no-orphans", severity: "error", from: { orphan: true }, to: {} },
                {
                  name: "service-is-framework-free",
                  severity: "error",
                  from: { path: "^src/greetings/service\\\\.ts$" },
                  to: { pathNot: "^src/greetings/(service|repository)\\\\.ts$" },
                },
                {
                  name: "routes-only-use-service",
                  severity: "error",
                  from: { path: "^src/greetings/routes\\\\.ts$" },
                  to: { path: "^src/", pathNot: "^src/greetings/service\\\\.ts$" },
                },
                {
                  name: "repository-is-framework-free",
                  severity: "error",
                  from: { path: "^src/greetings/repository\\\\.ts$" },
                  to: { pathNot: "^src/greetings/repository\\\\.ts$" },
                },
                {
                  name: "features-do-not-import-composition",
                  severity: "error",
                  from: { path: "^src/greetings/" },
                  to: { path: "^src/main\\\\.ts$" },
                },
              ],
              options: {
                doNotFollow: { path: "node_modules" },
                tsConfig: { fileName: "tsconfig.json" },
                tsPreCompilationDeps: true,
              },
            };
        """)


def _greeting_service() -> dict[str, str]:
    return {
        "src/main.ts": _starter_text("""
            import Fastify from "fastify";
            import { serializerCompiler, validatorCompiler } from "fastify-type-provider-zod";
            import { greetingRoutes } from "./greetings/routes.ts";

            export function createApp() {
              const app = Fastify();
              app.setValidatorCompiler(validatorCompiler);
              app.setSerializerCompiler(serializerCompiler);
              app.register(greetingRoutes);
              return app;
            }

            if (import.meta.main) {
              await createApp().listen({ host: "127.0.0.1", port: 3000 });
            }
        """),
        "src/greetings/routes.ts": _starter_text("""
            import type { FastifyPluginCallbackZod } from "fastify-type-provider-zod";
            import { z } from "zod";
            import { greet } from "./service.ts";

            export const greetingRoutes: FastifyPluginCallbackZod = (app, _options, done) => {
              app.get(
                "/greetings/:name",
                {
                  schema: {
                    params: z.object({ name: z.string().min(1) }),
                    response: { 200: z.object({ message: z.string() }) },
                  },
                },
                (request) => ({ message: greet(request.params.name) }),
              );
              done();
            };
        """),
        "src/greetings/service.ts": _starter_text("""
            import { greeting } from "./repository.ts";

            export function greet(name: string): string {
              return `${greeting()}, ${name}!`;
            }
        """),
        "src/greetings/repository.ts": _starter_text("""
            export function greeting(): string {
              const greetings = { default: "Hello" };
              return greetings.default;
            }
        """),
        "tests/greetings.test.ts": _starter_text("""
            import { expect, test } from "vitest";
            import { createApp } from "../src/main.ts";

            test("greets a visitor over HTTP", async () => {
              const app = createApp();
              try {
                const response = await app.inject({ method: "GET", url: "/greetings/world" });
                expect(response.statusCode).toBe(200);
                expect(response.json()).toEqual({ message: "Hello, world!" });
              } finally {
                await app.close();
              }
            });
        """),
    }


def _starter_text(value: str) -> str:
    return dedent(value).strip() + "\n"
