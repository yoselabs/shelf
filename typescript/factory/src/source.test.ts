import { expect, test } from "vitest";
import { featureSource, showApp } from "./source";

test("a server that does not answer never shows the app, unless sample data was asked for", () => {
  expect(showApp(false, "down")).toBe(false);
  expect(showApp(false, "loading")).toBe(false);
  expect(showApp(false, "live")).toBe(true);
  expect(showApp(true, "down")).toBe(true);
});

test("features are sample only with ?demo, and a failed fetch is down, not invented", () => {
  expect(featureSource(false, "failed")).toBe("down");
  expect(featureSource(false, "pending")).toBe("loading");
  expect(featureSource(false, "ok")).toBe("live");
  expect(featureSource(true, "failed")).toBe("sample");
});
