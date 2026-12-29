import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["*/src/**/*.test.ts"],
    coverage: {
      provider: "v8",
      reporter: ["text"],
      include: ["*/src/**/*.ts"],
      exclude: ["**/*.test.ts", "**/fixture.ts"],
      thresholds: { lines: 90, branches: 70 },
    },
  },
});
