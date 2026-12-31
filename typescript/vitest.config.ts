import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["*/src/**/*.test.{ts,tsx}"],
    css: true,
    coverage: {
      provider: "v8",
      reporter: ["text"],
      include: ["*/src/**/*.ts", "factory/src/connection.tsx", "factory/src/features.tsx"],
      exclude: ["**/*.test.{ts,tsx}", "**/fixture.ts"],
      thresholds: { lines: 90, branches: 70 },
    },
  },
});
