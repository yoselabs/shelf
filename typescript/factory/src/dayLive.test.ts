import { fullDay } from "@shelf/ui-briefing/fixture";
import { home } from "@shelf/ui-briefing/model";
import { expect, test } from "vitest";
import { dayFromSnapshot } from "./dayLive";
import type { Snapshot } from "./live";

const NOW = 1_800_000_000;
const sample = fullDay(NOW);
const [first, second] = sample.runs;
const base: Snapshot = { cards: [], slots: [], queue: [], lanes: [], questions: [], needRuns: [], costs: [], tickets: {}, statuses: {} };

test("the live day drops replaced runs, counts work tokens, and reads today's spend from the server", () => {
  const lines =
    first && second
      ? [
          { ...first, position: { ...first.position, stop: "replaced" as const } },
          { ...second, freshTokens: 70, workTokens: 52_000 },
        ]
      : [];
  const day = dayFromSnapshot(
    {
      ...base,
      runLines: lines,
      spend: { since: NOW - 3600, usd: 22.01, launches: 14, unpriced: 2, workTokens: 1_250_000, usageUnknown: 1 },
      slots: [{ id: "feature/x", name: "feature/x", lane: "", state: "look", idleWhy: "leftovers from T-9: a.py" }],
      lanes: [
        {
          id: "codex",
          name: "codex",
          state: "unavailable",
          unused: true,
          note: "the codex program is missing",
          windowPct: null,
          slots: [],
          running: [],
          waiting: [],
        },
      ],
    },
    NOW,
  );
  expect(day.runs.map((r) => [r.id, r.freshTokens])).toEqual([[second?.id, 52_000]]);
  expect(day.slots[0]).toMatchObject({ name: "feature/x", look: true });
  expect(day.plans[0]).toMatchObject({ unused: true, unavailable: "the codex program is missing" });
  expect(home(day, []).since).toBe(
    "Today: $22.01 for 14 agent starts, 2 of them without a price, 1.3M tokens of work, 1 start did not report tokens.",
  );
  const quiet = dayFromSnapshot({ ...base, spend: { since: NOW, usd: 0, launches: 0, unpriced: 0, workTokens: 0, usageUnknown: 0 } }, NOW);
  expect(home(quiet, []).since).toBe("");
  const unknown = dayFromSnapshot(
    { ...base, spend: { since: NOW, usd: 0, launches: 1, unpriced: 1, workTokens: 0, usageUnknown: 1 } },
    NOW,
  );
  expect(home(unknown, []).since).toBe(
    "Today: no price known for 1 agent start, 1 of them without a price, 1 start did not report tokens.",
  );
  expect(dayFromSnapshot(base, NOW).today).toEqual({ costUsd: null, freshTokens: null });
});
