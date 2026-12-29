import assert from "node:assert/strict";
import test from "node:test";
import { createElapsedClock } from "../src/static_kit/elapsed.js";

const sample = (execution, extra = {}) => ({ execution, number: 1, elapsed_ms: 119_999, quiet_ms: 119_999, frozen: false, ...extra });

test("the clock interpolates, never shrinks, ignores older samples and stops when frozen", () => {
  let now = 1000;
  const clock = createElapsedClock({ now: () => now });
  const first = sample("a");
  clock.receive(first);
  now += 1001;
  clock.receive(first);
  clock.receive({ ...first, number: 0, elapsed_ms: 0 });
  assert.equal(clock.elapsed("a"), 121_000);
  clock.receive({ ...first, number: 2, elapsed_ms: 120_000, quiet_ms: 120_000 });
  now += 1000;
  assert.equal(clock.elapsed("a"), 122_000);
  assert.equal(clock.quiet("a"), 122_000);
  clock.receive({ ...first, number: 3, elapsed_ms: 121_000, quiet_ms: 1000 });
  assert.equal(clock.elapsed("a"), 122_000);
  assert.equal(clock.quiet("a"), 1000);
  clock.receive(null);
  clock.receive(sample("b", { elapsed_ms: 3000, quiet_ms: 0 }));
  assert.equal(clock.elapsed("b"), 3000);
  assert.equal(clock.elapsed("none"), null);
  clock.receive(sample("a", { number: 4, elapsed_ms: 125_000, quiet_ms: 2000, frozen: true }));
  now += 5000;
  assert.equal(clock.elapsed("a"), 125_000);
  clock.receive(sample("a", { number: 5, elapsed_ms: 1 }));
  assert.equal(clock.elapsed("a"), 125_000);
});
