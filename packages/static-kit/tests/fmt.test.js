import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fmtDur, fmtSpan, humanCount } from "../src/static_kit/fmt.js";

const golden = JSON.parse(readFileSync(new URL("../../timefmt/tests/golden/fmt_dur.json", import.meta.url), "utf8"));

test("fmtDur passes timefmt's golden table", () => {
  for (const [ms, text] of golden.cases) assert.equal(fmtDur(ms), text, `${ms}ms`);
});

test("fmtSpan reads like timefmt.fmt_span", () => {
  const cases = [
    [0, "0m"],
    [-90, "0m"],
    [59, "0m"],
    [720, "12m"],
    [11_220, "3h07m"],
    [86_400, "1d0h"],
    [191_000, "2d5h"],
  ];
  for (const [seconds, text] of cases) assert.equal(fmtSpan(seconds), text);
});

test("humanCount reads like timefmt.human_count, halves to the even neighbour", () => {
  const cases = [
    [0, "0"],
    [950, "950"],
    [12_400, "12k"],
    [999_999, "1.0M"],
    [1_500_000, "1.5M"],
    [-2_500_000, "-2.5M"],
    [1500, "2k"],
    [2500, "2k"],
  ];
  for (const [n, text] of cases) assert.equal(humanCount(n), text, String(n));
});
