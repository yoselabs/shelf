// @vitest-environment jsdom

import { expect, test } from "vitest";
import { dataMode, featureSource, showApp } from "./source";

test("a server that does not answer never shows the app, unless sample data was asked for", () => {
  expect(showApp("factory", "down")).toBe(false);
  expect(showApp("factory", "loading")).toBe(false);
  expect(showApp("factory", "live")).toBe(true);
  expect(showApp("demo", "down")).toBe(true);
});

test("features are sample only with ?demo, and a failed fetch is down, not invented", () => {
  expect(featureSource("factory", "failed")).toBe("down");
  expect(featureSource("factory", "pending")).toBe("loading");
  expect(featureSource("factory", "ok")).toBe("live");
  expect(featureSource("demo", "failed")).toBe("sample");
});

test("demo mode is read from the address", () => {
  expect(dataMode()).toBe("factory");
  window.history.pushState({}, "", "/?demo");
  expect(dataMode()).toBe("demo");
});
