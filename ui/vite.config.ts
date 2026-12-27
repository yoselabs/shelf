import { readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

const OUT = fileURLToPath(new URL("../packages/factory-ui/src/factory_ui/page", import.meta.url));

const gzipPage = (): Plugin => {
  let out = OUT;
  return {
    name: "gzip-page",
    apply: "build",
    configResolved(config) {
      out = config.build.outDir;
    },
    closeBundle() {
      const page = join(out, "index.html");
      writeFileSync(`${page}.gz`, gzipSync(readFileSync(page), { level: 9 }));
      rmSync(page);
    },
  };
};

export default defineConfig({
  root: fileURLToPath(new URL("./apps/factory", import.meta.url)),
  base: "./",
  plugins: [react(), viteSingleFile(), gzipPage()],
  build: { outDir: OUT, emptyOutDir: true },
});
