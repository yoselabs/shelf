import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

export default defineConfig({
  root: fileURLToPath(new URL("./apps/factory", import.meta.url)),
  base: "./",
  plugins: [react(), viteSingleFile()],
  build: { outDir: fileURLToPath(new URL("../packages/factory-ui/src/factory_ui/page", import.meta.url)), emptyOutDir: true },
});
