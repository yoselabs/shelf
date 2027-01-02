import { expect, test } from "vitest";
import { blockers, diffGaps, type EvidenceItem, type FeatureView, isSettled, type Point, pointState, standing } from "./review";

const point: Point = { id: "P-1", text: "Badge is visible", proof_kind: "test", status: "proven", evidence: [] };
const base: FeatureView = {
  id: "F-1",
  title: "Badge",
  state: "ready_for_review",
  tip: "current",
  base: "base",
  spec: { revision: 1, points: [point] },
  tasks: [],
  merges: [],
  evidence: { tip: "current", items: [] },
  findings: [],
};
const item = (status: EvidenceItem["status"], acceptance = point.id): EvidenceItem => ({
  id: `E-${status}`,
  acceptance,
  kind: "test",
  status,
  commit: "current",
  artifacts: [],
  summary: "Badge test",
});

test.each([
  ["proven", "proven"],
  ["failed", "failed"],
  ["stale", "stale"],
  ["unproven", "unproven"],
  ["needs_look", "look"],
  ["missing", "unproven"],
  ["waived", "waived"],
] as const)("%s evidence makes a promise %s", (status, expected) => {
  expect(pointState({ ...base, evidence: { tip: "current", items: [item(status)] } }, point)).toBe(expected);
});

test("a declared status cannot prove a promise without matching evidence", () => {
  expect(pointState(base, point)).toBe("unproven");
  expect(pointState({ ...base, evidence: { tip: "current", items: [item("proven", "P-other")] } }, point)).toBe("unproven");
});

test("old evidence is stale and a failure outweighs passing evidence regardless of order", () => {
  expect(pointState({ ...base, evidence: { tip: "old", items: [item("proven")] } }, point)).toBe("stale");
  for (const items of [
    [item("proven"), item("failed")],
    [item("failed"), item("proven")],
  ]) {
    expect(pointState({ ...base, evidence: { tip: "current", items } }, point)).toBe("failed");
  }
});

test.each([
  { kind: undefined, expected: "waived" },
  { kind: "waived" as const, expected: "waived" },
  { kind: "looked" as const, expected: "looked" },
])("an owner decision overrides stale or failed evidence: $kind", ({ kind, expected }) => {
  expect(
    pointState(
      {
        ...base,
        evidence: { tip: "old", items: [item("failed")] },
        review: { comments: [], waivers: [{ point: point.id, text: "Owner decision", at: 1, kind }] },
      },
      point,
    ),
  ).toBe(expected);
});

test.each([
  ["proven", true],
  ["waived", true],
  ["looked", true],
  ["failed", false],
  ["stale", false],
  ["unproven", false],
  ["look", false],
] as const)("%s is settled: %s", (state, expected) => {
  expect(isSettled(state)).toBe(expected);
});

test("diff gaps identify files whose displayed changes do not match their counts", () => {
  const view: FeatureView = {
    ...base,
    merges: [
      {
        task: "T-1",
        merge_sha: "merge",
        commits: 1,
        files: [
          {
            path: "badge.ts",
            adds: 1,
            dels: 1,
            hunks: [
              {
                header: "@@",
                lines: [
                  { t: "ctx", text: "unchanged", n: 1 },
                  { t: "add", text: "new", n: 2 },
                  { t: "del", text: "old", n: 2 },
                ],
              },
            ],
          },
          { path: "missing.ts", adds: 1, dels: 0 },
          { path: "truncated.ts", adds: 0, dels: 1, hunks: [] },
          { path: "empty.ts", adds: 0, dels: 0 },
        ],
      },
    ],
  };
  expect(diffGaps(view)).toEqual(["T-1|missing.ts", "T-1|truncated.ts"]);
  expect(blockers(view)).toEqual(["1 promise is not proven", "the code layer does not match the diff"]);
});

test.each([1, 2])("open fixes and unproven promises block review: %s", (count) => {
  const view: FeatureView = {
    ...base,
    spec: { revision: 1, points: Array.from({ length: count }, (_, i) => ({ ...point, id: `P-${i}` })) },
    review: {
      waivers: [],
      comments: [
        ...Array.from({ length: count }, (_, i) => ({
          id: `C-${i}`,
          anchor: { layer: 1 as const, ref: point.id },
          type: "fix" as const,
          text: "Fix badge",
          at: 1,
        })),
        { id: "change", anchor: { layer: 1, ref: point.id }, type: "change", text: "Try blue", at: 1 },
      ],
    },
  };
  expect(standing(view)).toEqual({
    total: count,
    proven: 0,
    failed: 0,
    stale: 0,
    unproven: count,
    look: 0,
    waived: 0,
    fixes: count,
    gaps: [],
  });
  expect(blockers(view)).toEqual(
    count === 1
      ? ["1 promise is not proven", "1 fix comment is still open"]
      : ["2 promises are not proven", "2 fix comments are still open"],
  );
});

test("passing evidence leaves no review blockers", () => {
  const view = { ...base, evidence: { tip: "current", items: [item("proven")] } };
  expect(standing(view)).toMatchObject({ proven: 1, unproven: 0, fixes: 0 });
  expect(blockers(view)).toEqual([]);
});
