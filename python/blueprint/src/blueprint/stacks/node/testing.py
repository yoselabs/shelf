from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint.stacks.node.floor.javascript import bases

if TYPE_CHECKING:
    from blueprint.testing import Repo


def node_workspace(repo: Repo) -> None:
    for name, text in bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write(
        "package.json",
        '{"private":true,"engines":{"node":">=24"},"packageManager":"pnpm@10.28.0","devDependencies":{'
        '"@biomejs/biome":"2.6.11","typescript":"7.1.2","vitest":"5.1.2","@vitest/coverage-v8":"5.1.2",'
        '"dependency-cruiser":"18.9.1","knip":"6.59.0","@types/node":"24.19.5","@types/react":"19.0.0",'
        '"@types/react-dom":"19.0.0","vite":"7.3.8"}}\n',
    )
    repo.write("pnpm-workspace.yaml", "packages: [backend, frontend, frontend/e2e]\n")
    repo.write(".config/blueprint.toml", "")
    packages = {
        "backend": '{"name":"backend","private":true,"type":"module","dependencies":{"fastify":"5.12.10"}}',
        "frontend": '{"name":"frontend","private":true,"type":"module","exports":"./src/value.tsx",'
        '"dependencies":{"react":"19.0.0","react-dom":"19.0.0"}}',
        "frontend/e2e": '{"name":"frontend-e2e","private":true,"type":"module","dependencies":{"frontend":"workspace:*"}}',
    }
    for floor, (folder, package) in enumerate(packages.items(), 91):
        base = "../../.config/blueprint" if folder == "frontend/e2e" else "../.config/blueprint"
        repo.write(f"{folder}/package.json", package + "\n")
        repo.write(f"{folder}/biome.json", json.dumps({"root": False, "extends": [f"{base}/biome.base.json"]}) + "\n")
        repo.write(
            f"{folder}/tsconfig.json",
            json.dumps(
                {
                    "extends": f"{base}/tsconfig.base.json",
                    "compilerOptions": {
                        "target": "ES2022",
                        "module": "ESNext",
                        "moduleResolution": "Bundler",
                        "jsx": "react-jsx",
                        "skipLibCheck": True,
                        "noEmit": True,
                    },
                    "include": ["**/*.ts", "**/*.tsx"],
                },
            )
            + "\n",
        )
        repo.write(
            f"{folder}/vitest.config.ts",
            'export default {test:{include:["**/*.test.{ts,tsx}"],coverage:{provider:"v8",'
            'include:["**/src/**/*.{ts,tsx}"],exclude:["**/*.test.{ts,tsx}"],thresholds:{'
            + ",".join(f"{metric}:{floor}" for metric in ("lines", "branches", "functions", "statements"))
            + "}}}};\n",
        )
        repo.write(f"{folder}/knip.json", '{"entry":["src/*.test.ts"],"project":["src/**/*.{ts,tsx}"]}\n')
        repo.write(
            f"{folder}/.dependency-cruiser.cjs",
            'module.exports={forbidden:[{name:"no-circular",severity:"error",from:{},to:{circular:true}}],'
            'options:{tsConfig:{fileName:"tsconfig.json"},doNotFollow:{path:"node_modules"}}};\n',
        )
    repo.write("frontend/vite.config.ts", 'export default {build:{lib:{entry:"src/value.tsx",formats:["es"]}}};\n')
    sources = {
        "backend/src/value.ts": 'import Fastify from "fastify"; export function value(){const app=Fastify();'
        'app.get("/",()=>({ok:true}));return app;}',
        "backend/src/value.test.ts": 'import {expect,test} from "vitest"; import {value} from "./value"; '
        'test("API",async()=>{const app=value();expect((await app.inject("/")).json()).toEqual({ok:true});await app.close();});',
        "frontend/src/value.tsx": "export function value(){return <h1>Brr</h1>;}",
        "frontend/src/value.test.ts": 'import {expect,test} from "vitest"; import {renderToStaticMarkup} from "react-dom/server"; '
        'import {value} from "./value"; test("page",()=>{expect(renderToStaticMarkup(value())).toBe("<h1>Brr</h1>");});',
        "frontend/e2e/src/value.ts": 'import {value as page} from "frontend"; export function value(){return page().type;}',
        "frontend/e2e/src/value.test.ts": 'import {expect,test} from "vitest"; import {value} from "./value"; '
        'test("page contract",()=>{expect(value()).toBe("h1");});',
    }
    for path, text in sources.items():
        repo.write(path, text + "\n")
