import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["*/src/**/*.test.{ts,tsx}"],
    css: true,
    coverage: {
      provider: "v8",
      reporter: ["text"],
      include: [
        "*/src/**/*.ts",
        "kit/src/**/*.tsx",
        "work/src/**/*.tsx",
        "briefing/src/**/*.tsx",
        "floor/src/**/*.tsx",
        "feature/src/**/*.tsx",
        "compare/src/**/*.tsx",
        "review/src/**/*.tsx",
        "factory/src/connection.tsx",
        "factory/src/features.tsx",
        "factory/src/Gallery.tsx",
      ],
      exclude: ["**/*.test.{ts,tsx}", "**/fixture.ts"],
      thresholds: { lines: 90, branches: 70 },
    },
  },
});
